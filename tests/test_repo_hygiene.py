"""The repo itself: uv.lock's own version follows pyproject (a stale lock made every `uv run` dirty the tree)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_uv_lock_version_matches_pyproject():
    want = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)
    lock = (ROOT / "uv.lock").read_text()
    got = re.search(r'\[\[package\]\]\nname = "shipops"\nversion = "([^"]+)"', lock).group(1)
    assert got == want, f"uv.lock says {got}, pyproject {want}: run `uv lock` with the version bump"
