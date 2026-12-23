"""Work-org projects merge on the VM: no merge denies, a hook that wants the owner's own "merge N"."""
import json
import subprocess
import sys

from shipops import cloudinit, config, context, workmerge

S = config.Settings(raw={"git": {"vm_merge_owners": ["nutanix"]}})


def run_hook(tmp_path, cmd, last):
    t = tmp_path / "t.jsonl"
    t.write_text("\n".join(json.dumps(e) for e in [
        {"type": "user", "message": {"content": "earlier"}},
        {"type": "user", "message": {"content": last}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]}}]) + "\n")
    h = tmp_path / "hook.py"
    h.write_text(workmerge.HOOK)
    r = subprocess.run([sys.executable, str(h)], input=json.dumps({"tool_input": {"command": cmd}, "transcript_path": str(t)}),
                       capture_output=True, text=True)
    return r.returncode


def test_hook(tmp_path):
    ok = "gh pr merge 36 --squash --match-head-commit 58559bda8"
    assert run_hook(tmp_path, ok, "merge 36") == 0
    assert run_hook(tmp_path, ok, "Merge 36") == 0
    assert run_hook(tmp_path, ok, "merge 35") == 2
    assert run_hook(tmp_path, ok, "merge 36 and then release") == 2
    assert run_hook(tmp_path, "gh pr merge 36 --squash", "merge 36") == 2          # no pinned commit
    assert run_hook(tmp_path, "gh api repos/o/r/pulls/36/merge -X PUT", "merge 36") == 2
    assert run_hook(tmp_path, "gh pr view 36", "anything") == 0                     # not a merge


def test_settings_and_files():
    work = {"name": "acme", "owner": "nutanix", "repo": "nutanixservices/acme"}
    home = {"name": "satmux", "owner": "personal", "repo": "example-org/satmux"}
    s = workmerge.claude_settings(cloudinit.CLAUDE_SETTINGS, work, S)
    assert "Bash(gh pr merge:*)" not in s["permissions"]["deny"] and "Bash(gh pr merge:*)" in s["_drop"]
    assert s["hooks"]["PreToolUse"][0]["hooks"][0]["command"] == workmerge.HOOK_PATH
    assert "Bash(gh pr merge:*)" in cloudinit.CLAUDE_SETTINGS["permissions"]["deny"]        # base untouched
    assert workmerge.claude_settings(cloudinit.CLAUDE_SETTINGS, home, S) is cloudinit.CLAUDE_SETTINGS
    paths = [f[0] for f in context.files_for(work, S, False)]
    assert workmerge.HOOK_PATH in paths and workmerge.HOOK_PATH not in [f[0] for f in context.files_for(home, S, False)]
