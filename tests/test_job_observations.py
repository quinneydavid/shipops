"""Observe GitHub execution independently of JIT runner allocation and cleanup."""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from shipops import ghsource, registry

START = "ci-job-started"
END = "ci-job-finished"
WHEN = "2026-12-18T03:10:00Z"
RUNNING = {"id": 75, "status": "in_progress", "runner_name": "worker-a"}
DONE = {**RUNNING, "status": "completed", "started_at": WHEN, "conclusion": "success"}


class Settings:
    def get(self, key, default=None):
        source = {"type": "github", "org": "private", "labels": ["mac-ci"]}
        pool = {"provider": "tart", "hosts": [{"host": "mac.example", "user": "launcher"}], "template": "image"}
        return {"launcher.sources": {"managed": source}, "launcher.pools": {"mac": pool, "other": pool}}.get(key, default)


def vm(reg, name="worker-a", pool="mac", job="75", source="managed"):
    vid = reg.vm_add(pool, name, state="running")
    reg.vm_set(vid, source=source, job=job, info={"repo": "private/app", "started": 1000})
    return vid


def poll(reg, response, *, now=1010):
    requests, destroyed = [], []

    class GH:
        def api(self, method, path):
            if "/actions/jobs/" in path:
                requests.append(path)
                if isinstance(response, Exception):
                    raise response
                return response
            return {}

    ghsource.tick(Settings(), reg, None, lambda _, p, v: destroyed.append(v["id"]),
                  now=now, gh_for=lambda s: GH(), out=lambda _: None)
    return requests, destroyed


def events(reg):
    return [(r["actor"], r["action"], r["project"], json.loads(r["detail"])) for r in reg.db.execute(
        "SELECT * FROM audit WHERE action LIKE 'ci-job-%' ORDER BY rowid")]


def expected(unit, pool="mac"):
    return [("launcher", phase, None, {"job": 75, "pool": pool, "unit": unit}) for phase in (START, END)]


def test_observations_match_real_runner_and_discard_private_payload(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    vm(reg)
    actual = vm(reg, name="worker-b", pool="other", job="76")
    # GitHub gave job 75 to the runner allocated for job 76.
    body = {**RUNNING, "runner_name": "worker-b", "name": "private job",
            "steps": [{"name": "private step"}], "url": "https://git.example/private"}
    poll(reg, body)
    assert events(reg) == expected(actual, "other")[:1]
    reg.db.close()
    reg = registry.Registry(tmp_path / "r.db")
    poll(reg, body)
    poll(reg, {**body, "status": "completed", "conclusion": "cancelled"})
    poll(reg, body)  # late result after completion
    assert events(reg) == expected(actual, "other")


def test_short_job_executes_between_polls(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    unit = vm(reg)
    requests, destroyed = poll(reg, DONE)
    assert requests == ["/repos/private/app/actions/jobs/75"] and destroyed == [unit]
    assert events(reg) == expected(unit)
    poll(reg, DONE)  # cleanup retry
    assert events(reg) == expected(unit)


@pytest.mark.parametrize("response", [
    {}, RuntimeError("unavailable"), {**RUNNING, "status": "queued"}, {**RUNNING, "id": 76},
    {**DONE, "conclusion": "skipped", "steps": [DONE]}, {**DONE, "conclusion": "cancelled"}, {**DONE, "started_at": None},
    {**DONE, "runner_name": None}, {**DONE, "runner_name": "external"}, {**DONE, "runner_name": "another-source"},
])
def test_no_phantom_work_on_cleanup_or_missing_execution(tmp_path, response):
    reg = registry.Registry(tmp_path / "r.db")
    unit = vm(reg)
    vm(reg, name="another-source", source="elsewhere")
    _, destroyed = poll(reg, response, now=1000 + ghsource.JOB_TIMEOUT + 1)
    assert destroyed == [unit]
    assert not events(reg)


def test_ambiguous_runner_is_ignored(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    vm(reg)
    vm(reg, pool="other", job="76")
    poll(reg, DONE)
    assert not events(reg)


def test_cancelled_short_job_has_executed_step(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    unit = vm(reg)
    step = {"name": "private", "status": "completed", "conclusion": "success", "started_at": WHEN}
    poll(reg, {**DONE, "conclusion": "cancelled", "steps": [step]})
    assert events(reg) == expected(unit)


def test_observer_failure_never_changes_cleanup(tmp_path, monkeypatch):
    reg = registry.Registry(tmp_path / "r.db")
    unit = vm(reg)

    def unavailable(*args, **kwargs):
        raise RuntimeError("observation unavailable")

    monkeypatch.setattr(reg, "observe_ci_job", unavailable)
    _, destroyed = poll(reg, DONE)
    assert destroyed == [unit] and not events(reg)


def test_overlapping_ticks_share_a_single_pair(tmp_path):
    reg = registry.Registry(tmp_path / "r.db")
    unit = vm(reg)

    def observe(_):
        other = registry.Registry(reg.path)
        try:
            other.observe_ci_job(75, "mac", unit, started=True, completed=True)
        finally:
            other.db.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(observe, range(12)))
    assert events(reg) == expected(unit)


def test_idle_ticks_use_index_without_reopening_the_job(tmp_path, monkeypatch):
    from unittest.mock import Mock

    reg = registry.Registry(tmp_path / "r.db")
    unit = vm(reg)
    poll(reg, RUNNING)
    # The start survives a launcher restart and a long unrelated audit trail.
    with reg.db:
        reg.db.executemany("INSERT INTO audit VALUES (?, 'gate', 'test', NULL, '{}')",
                           ((i,) for i in range(2000)))
    reg.db.close()
    reg = registry.Registry(reg.path)
    observe = Mock(wraps=reg.observe_ci_job)
    monkeypatch.setattr(reg, "observe_ci_job", observe)
    statements = []
    reg.db.set_trace_callback(statements.append)
    poll(reg, RUNNING)
    assert not observe.called
    assert not any("BEGIN IMMEDIATE" in sql for sql in statements)
    query = next(sql for sql in statements if "FROM audit" in sql)
    plan = reg.db.execute("EXPLAIN QUERY PLAN " + query).fetchall()
    assert any("SEARCH audit USING INDEX" in row["detail"] for row in plan)
    poll(reg, DONE)
    # The runner can outlive its assigned job. Cleanup must still run.
    _, destroyed = poll(reg, DONE)
    poll(reg, RUNNING)
    observe.assert_called_once()
    assert destroyed == [unit] and events(reg) == expected(unit)
    reg.db.close()


@pytest.mark.parametrize("conclusion, result", [
    ("success", {"passed": 1}), ("failure", {"failed": 1}), ("timed_out", {"failed": 1}), ("neutral", None), ("cancelled", None),
])
def test_a_result_is_counted_once_per_pool(tmp_path, conclusion, result):
    reg = registry.Registry(tmp_path / "r.db")
    unit = vm(reg)
    poll(reg, RUNNING)
    assert reg.ci_results() == {}
    body = {**DONE, "conclusion": conclusion}
    poll(reg, body)
    poll(reg, body)
    assert events(reg) == expected(unit)
    assert reg.ci_results() == ({"mac": result} if result else {})
    private = [r["detail"] for r in reg.db.execute("SELECT detail FROM audit WHERE action IN ('job-passed', 'job-failed')")]
    assert private == ['{"pool": "mac"}'] * bool(result)
