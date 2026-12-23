"""shipops run <builder> -- <cmd>: one command in a fresh checkout, queued like a build."""
import pytest

from shipops import buildq, config
from shipops.registry import Registry

SHA = "a" * 40
S = config.Settings(raw={"builders": {"mac": {"kind": "apple", "host": "192.0.2.5", "user": "b", "command": "x"},
                                      "win": {"kind": "windows", "host": "192.0.2.6", "user": "b", "command": "x"}}})
YAML = "builds:\n  - {name: ios, builder: mac}\n"


def test_queue_run_only_on_own_builders(tmp_path):
    reg = Registry(tmp_path / "r.db")
    out = buildq.queue_run(S, reg, "acme", "mac", "main", "swift test", YAML, lambda r: SHA)
    j = reg.job_get(out["id"])
    assert j["mode"] == "run" and j["command"] == "swift test" and j["sha"] == SHA
    with pytest.raises(buildq.BuildError, match="not a builder of this project"):
        buildq.queue_run(S, reg, "acme", "win", "main", "dir", YAML, lambda r: SHA)
    with pytest.raises(buildq.BuildError, match="characters"):
        buildq.queue_run(S, reg, "acme", "mac", "main", "x" * 3000, YAML, lambda r: SHA)
    assert "swift test" in buildq.finished_text({**j, "id": None}, {"exit": 0, "result": {}})


def test_run_script_keeps_token_off_command_line():
    s = buildq.run_script("apple", "example-org/acme", SHA, "echo hi")
    assert "SHIPOPS_GIT_TOKEN_FILE" in s and SHA in s and "echo hi" not in s   # the command goes base64
    w = buildq.run_script("windows", "example-org/acme", SHA, "dotnet test")
    assert "dotnet test" in w and "fetch -q --depth 1" in w
    with pytest.raises(buildq.BuildError):
        buildq.run_script("apple", "bad repo;rm", SHA, "x")
