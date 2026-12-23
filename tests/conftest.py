import pytest



@pytest.fixture(autouse=True)
def _build_logs_in_tmp(tmp_path, monkeypatch):
    """Build logs kept by ShipOps go to the test's tmp dir, never the user's home."""
    monkeypatch.setenv("SHIPOPS_BUILD_LOGS", str(tmp_path / "build-logs"))
