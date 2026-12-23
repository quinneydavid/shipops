"""The guides every project VM gets (context.guides)."""
import subprocess

from shipops import context


def test_guides_land_in_the_docs_folder(tmp_path):
    files = context.guides()
    assert "~/.config/shipops/docs/gpu-jobs.md" in [f[0] for f in files]
    text = context.script(files, None, None, None)
    # Only the guides' own lines: the rest changes git settings.
    lines = [x for x in text.split("\n") if x.startswith(("set -e", "mkdir")) or "/docs/" in x]
    subprocess.run(["bash", "-c", "\n".join(lines)], check=True, env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"})
    out = (tmp_path / ".config/shipops/docs/gpu-jobs.md").read_text()
    assert "gpu_jobs:" in out and "__capture" in out
