"""The free share of the local graphics card reaches the War Room as one number with its own deadline."""
import json

import pytest

from shipops import tv, tvfeed

NOW = 1_800_000_000


def report(tmp_path, body):
    path = tmp_path / "gpu.json"
    path.write_text(body if isinstance(body, str) else json.dumps(body))
    return tvfeed.gpu_observation(str(path), NOW)


def test_a_measured_share_keeps_its_own_deadline(tmp_path):
    gpu = report(tmp_path, {"observed_at": NOW - 20, "free_percent": 62.7})
    assert gpu == (NOW - 20, 62)
    env = tv.environment([], "UTC", now=NOW, gpu=gpu)
    assert (env["gpu_free"], env["gpu_valid_until"]) == (62, NOW - 20 + tv.GPU_TTL)
    # Reading the same report again never makes it younger.
    assert "gpu_free" not in tv.environment([], "UTC", now=NOW - 20 + tv.GPU_TTL, gpu=gpu)


@pytest.mark.parametrize("body", [
    "{", "[]", {"observed_at": NOW}, {"observed_at": NOW + 1, "free_percent": 5}, {"observed_at": NOW - tv.GPU_TTL, "free_percent": 5},
    {"observed_at": NOW, "free_percent": 101}, {"observed_at": NOW, "free_percent": -1}, {"observed_at": NOW, "free_percent": True},
    {"observed_at": NOW, "free_percent": "50"}, {"observed_at": NOW, "free_percent": 50, "card": "private"},
])
def test_anything_else_is_no_reading(tmp_path, body):
    assert report(tmp_path, body) is None


def test_no_report_adds_no_field(tmp_path):
    assert tvfeed.gpu_observation(str(tmp_path / "missing.json"), NOW) is None
    for gpu in (None, (NOW, 101), (NOW, 5.5), (NOW + 5, 5), "50", (NOW,)):
        assert not {"gpu_free", "gpu_valid_until"} & tv.environment([], "UTC", now=NOW, gpu=gpu).keys()
