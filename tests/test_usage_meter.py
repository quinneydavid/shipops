"""Run the actual project-side meter against synthetic transcripts only."""
import json
import subprocess
import sys

import pytest

from shipops import controller, tv, tvfeed


def record(usage, identity="a", **fields):
    return {"type": "assistant", "timestamp": "2020-01-01T00:00:00Z", "requestId": identity,
            "message": {"id": identity, "usage": usage}, **fields}


def sample(root, *lines):
    folder = root / "shipops-example"
    folder.mkdir(exist_ok=True)
    (folder / "trial.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    result = subprocess.run([sys.executable, "-", str(root), "*shipops-example"], input=controller.TOKENS_PY,
                            capture_output=True, text=True, check=True)
    assert not result.stderr
    values = result.stdout.split()
    assert len(values) == 2
    return [json.loads(v) for v in values]


def test_missing_measurement_never_starts_a_trip(tmp_path):
    amount, today = sample(tmp_path, None, [], record({}, "a"), record({"other": 11}),
                           record({"input_tokens": 500}, type="user", content="PRIVATE"))
    assert (amount, today) == (None, None)
    old = controller.telemetry(controller.parse_probe(json.dumps({"load": 1, "tokens": amount})), {}, 10)
    first = controller.telemetry(controller.parse_probe('{"load":1,"tokens":1000}'), old, 20)
    assert first["tokens_per_minute"] is None
    assert list(tvfeed.changes(tv.project(old), tv.project(first))) == []
    assert sample(tmp_path, record({"input_tokens": 0}, timestamp=None)) == [0, 0]
    assert list(tvfeed.changes({"tokens": 0}, {"tokens": 5})) == [("harvest", 5)]


def test_bad_dates_do_not_invent_a_daily_zero(tmp_path):
    msg = record({"output_tokens": 10, "cache_read_input_tokens": 100}, timestamp=None)
    assert sample(tmp_path, msg, msg, record({"input_tokens": 4}, "b")) == [114, None]
    assert sample(tmp_path, record({"input_tokens": 4}, "b")) == [4, 0]


@pytest.mark.parametrize("bad", [-1, True, "4", 0.5, {}, []])
def test_bad_counter_cannot_rebase_the_meter(tmp_path, bad):
    assert sample(tmp_path, record({"input_tokens": 4}), record({"output_tokens": bad}, "b")) == [None, None]
    probe = controller.parse_probe(json.dumps({"load": 1, "tokens": bad, "tokens_today": bad}))
    result = controller.telemetry(probe, {"tokens": 1, "probe_at": 30}, 40)
    assert result["probe_ok"] and result["tokens"] is result["tokens_today"] is result["tokens_per_minute"] is None
