"""Every dashboard script must parse as an ES module (what the browser does); `node --check` alone missed a
duplicate `const` in app.js and the whole dashboard went blank (17 Nov)."""
import glob
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
@pytest.mark.parametrize("path", sorted(glob.glob("shipops/web/static/js/*.js")))
def test_script_parses_as_module(path):
    r = subprocess.run(["node", "--input-type=module", "--check"], stdin=open(path), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-400:]
