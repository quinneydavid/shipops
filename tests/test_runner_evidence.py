"""ARC evidence stays on the server. Snapshot totals must not imply runner allocation or job completion."""
import json

import pytest

from shipops import config, ghsource, registry, tv

POOL = {"name": "private-pool", "platform": "linux", "provider": "arc"}
RUNNER = {"id": 928312, "name": "node.private.example", "busy": True, "status": "online",
          "labels": [{"name": "private-label"}]}
JOB = {"id": 7238444, "runner_id": RUNNER["id"], "runner_name": RUNNER["name"], "status": "in_progress",
       "labels": ["self-hosted", "PRIVATE-LABEL"], "name": "private operation"}
QUEUED = {"id": 7238445, "status": "queued", "labels": ["private-label"], "created_at": "2026-01-01T00:00:00Z"}


def report(jobs, runners=None):
    settings = config.Settings({"launcher": {"pools": {"private-pool": {
        "provider": "arc", "org": "private-org", "scale_set": "private-label"}}}})
    pages = iter([{"runners": [RUNNER] if runners is None else runners},
                  {"repositories": [{"full_name": "private-org/private-repo"}]},
                  {"workflow_runs": [{"id": 17, "status": "in_progress"}]}, {"jobs": jobs}])

    class GH:
        def api(self, method, path):
            assert method == "GET"
            return next(pages)

    arc = ghsource.arc_report(settings, gh_for=lambda _: GH())["private-pool"]
    assert not list(pages)
    return tv.infrastructure([], {"pools": [{**POOL, "arc": arc}]}, [])["pools"][0]


def test_existing_open_run_pages_supply_job_evidence(monkeypatch):
    monkeypatch.setattr(ghsource.time, "time", lambda: 1767225700)
    row = report([JOB, JOB, QUEUED, QUEUED, {**QUEUED, "id": 2, "created_at": "2026-01-01T00:01:00Z"},
                  {**QUEUED, "id": 3, "labels": ["unrelated"]}])
    assert row == {"platform": "linux", "id": 0, "online": 1, "busy": 1, "queued": 2, "confirmed_running": 1,
                   "oldest_queued_age_s": 100, "waiting": [], "units": []}


@pytest.mark.parametrize("jobs, runners", [
    ([], [RUNNER]), ([JOB], [RUNNER, RUNNER]), ([JOB], [{**RUNNER, "status": "offline"}]),
    ([JOB], [{**RUNNER, "busy": False}]), ([JOB], [{**RUNNER, "busy": "yes"}]),
    ([{**JOB, "id": True}], [RUNNER]), ([{**JOB, "runner_id": 6}], [RUNNER]),
    ([{**JOB, "runner_name": "different"}], [RUNNER]), ([{**JOB, "status": "completed"}], [RUNNER]),
    ([JOB, {**JOB, "status": "completed"}], [RUNNER]),
    ([JOB, {**JOB, "id": 2}], [RUNNER]), ([{**JOB, "labels": ["unrelated"]}], [RUNNER]),
])
def test_only_an_unambiguous_live_assignment_can_confirm_execution(jobs, runners):
    assert "confirmed_running" not in report(jobs, runners)


@pytest.mark.parametrize("stamp", ["2026-01-01T00:00:00", "", "private", None, 12, "9999-01-01T00:00:00Z"])
def test_incomplete_or_invalid_age_is_unknown(stamp):
    row = report([QUEUED, {**QUEUED, "id": 2, "created_at": stamp}])
    assert row["queued"] == 2 and "oldest_queued_age_s" not in row


def test_missing_actions_page_is_not_a_zero_queue():
    assert "queued" not in report(None)
    assert report([])["queued"] == 0


def test_projection_checks_types_ranges_and_provider():
    stats = {"confirmed_running": True, "oldest_queued_age_s": "private", "busy": 3, "queued": 1}
    for arc in (stats, {**stats, "confirmed_running": 4, "oldest_queued_age_s": -1},
                {**stats, "queued": 0, "oldest_queued_age_s": 20}):
        row = tv.infrastructure([], {"pools": [{**POOL, "arc": arc}]}, [])["pools"][0]
        assert "confirmed_running" not in row and "oldest_queued_age_s" not in row
    managed = {**POOL, "provider": "nutanix", "confirmed_running": 1, "oldest_queued_age_s": 10, "busy": 1, "queued": 1}
    row = tv.infrastructure([], {"pools": [managed]}, [])["pools"][0]
    assert "confirmed_running" not in row and "oldest_queued_age_s" not in row


def test_waiting_totals_cover_pools_beyond_the_existing_display_limit(tmp_path):
    reg = registry.Registry(tmp_path / "queue.db")
    with reg.db:
        reg.db.executemany("INSERT INTO runner_jobs (project, job, label, pool, name, created) "
                           "VALUES ('private', 'private', 'private', ?, 'private', 1)",
                           [(name,) for name in ["a"] + ["b"] * 202 + ["c"] * 3])
    reg.runner_job_set(2, state="done")
    raw = {"pools": [{"name": name, "platform": "windows", "provider": "nutanix"} for name in "abc"]}
    rows = tv.infrastructure([], raw, reg.runner_queue())["pools"]
    assert rows[0]["waiting"] == [1] and "waiting_total" not in rows[0]
    assert rows[1]["waiting"] == list(range(3, 202)) and rows[1]["waiting_total"] == 201
    assert rows[2]["waiting"] == [] and rows[2]["waiting_total"] == 3
    assert "private" not in json.dumps(rows)
    reg.db.close()


def test_repo_without_workflow_runs_does_not_erase_other_arc_work():
    settings = config.Settings({"launcher": {"pools": {"linux": {
        "provider": "arc", "org": "example", "scale_set": "private-label"}}}})

    class GH:
        def api(self, method, path):
            if "/actions/runners?" in path:
                return {"runners": [RUNNER]}
            if path.startswith("/installation/"):
                return {"repositories": [{"full_name": "example/" + name} for name in ("one", "empty", "two")]}
            if "/empty/" in path:
                return {}
            if "/jobs?" in path:
                return {"jobs": [JOB if "/one/" in path else QUEUED]}
            return {"workflow_runs": [{"id": 17, "status": "in_progress"}]}

    arc = ghsource.arc_report(settings, gh_for=lambda _: GH())["linux"]
    assert "error" not in arc
    assert arc["busy"] == arc["confirmed_running"] == arc["queued"] == 1


def test_a_waiting_job_that_was_cancelled_is_counted_once():
    past, repo = {}, "example/app"
    ended = {2: {"status": "completed", "conclusion": "cancelled", "steps": []},
             3: {"status": "completed", "conclusion": "success", "started_at": "2026-01-01T00:00:00Z"},
             4: {"status": "completed", "conclusion": "cancelled",
                 "steps": [{"status": "completed", "conclusion": "success", "started_at": "2026-01-01T00:00:00Z"}]}}
    reads = []

    class GH:
        def api(self, method, path):
            jid = int(path.rsplit("/", 1)[1])
            reads.append(jid)
            if jid not in ended:
                raise RuntimeError("not readable")
            return ended[jid]

    def reading(**jobs):
        return {(repo, int(k[1:])): (v, None, None, None) for k, v in jobs.items()}

    assert ghsource._count_cancelled(GH(), reading(j1="queued", j2="queued", j3="queued", j4="queued", j5="queued", j6="queued"), past) == 0
    assert reads == []
    assert ghsource._count_cancelled(GH(), reading(j1="queued", j6="in_progress"), past) == 1
    assert reads == [2, 3, 4, 5]
    assert ghsource._count_cancelled(GH(), reading(j1="queued"), past) == 1 and len(reads) == 4


def test_results_of_ended_jobs_are_counted_once_and_unknown_ones_never():
    past, repo, when = {}, "example/app", "2026-01-01T00:00:00Z"
    ended = {jid: {"status": "completed", "conclusion": word, "started_at": when} for jid, word in enumerate(
        ("success", "failure", "timed_out", "cancelled", "skipped", "neutral"), 1)}
    reads = []

    class GH:
        def api(self, method, path):
            reads.append(int(path.rsplit("/", 1)[1]))
            return ended[reads[-1]]

    def reading(**jobs):
        return {(repo, int(k[1:])): (v, None, None, None) for k, v in jobs.items()}

    zero = {"passed_total": 0, "failed_total": 0}
    running = {f"j{n}": "in_progress" for n in range(1, 9)}
    assert ghsource._count_results(GH(), reading(**running), past) == zero and not reads
    # 7 is not readable. 8 still runs, and 9 was never seen while it was open.
    assert ghsource._count_results(GH(), reading(j8="in_progress", j9="completed"), past) == {"passed_total": 1, "failed_total": 2}
    assert reads == [1, 2, 3, 4, 5, 6, 7]
    assert ghsource._count_results(GH(), reading(j8="queued"), past) == {"passed_total": 1, "failed_total": 2}
    assert len(reads) == 7
    # A short job that waited at one reading and had passed at the next.
    past = {}
    ghsource._count_cancelled(GH(), reading(j1="queued"), past)
    ghsource._count_cancelled(GH(), {}, past)
    assert ghsource._count_results(GH(), {}, past) == {"passed_total": 1, "failed_total": 0}


def test_the_feed_carries_results_as_counts_only():
    ends = {"passed_total": 7, "failed_total": 2}
    raw = {"pools": [{"name": "a", "platform": "macos", "provider": "tart", **ends, "last_job": "secret"},
                     {**POOL, "arc": ends}, {"name": "c", "platform": "windows", "passed_total": True, "failed_total": -1}],
           "builders": [{"kind": "windows", "running": [], "name": "secret", "recent": [{"target": "secret"}], **ends}]}
    out = tv.infrastructure([], raw, [])
    assert [{k: v for k, v in p.items() if k.endswith("total")} for p in out["pools"]] == [ends, ends, {}]
    assert out["builders"] == [{"kind": "windows", "running": [], **ends}]
    assert "secret" not in json.dumps(out)


def test_the_feed_carries_cancellations_without_names():
    out = tv.infrastructure([], {"pools": [{"name": "a", "platform": "macos", "provider": "tart"}, {"name": "b", "platform": "windows"}],
                                 "builders": [{"kind": "apple", "running": [], "queued": 1, "cancelled_total": 4, "name": "secret"}]},
                            [], [{"pool": "a", "id": 9}, {"pool": "b", "id": 8}, {"pool": "a", "id": True}])
    assert [p["cancelled"] for p in out["pools"]] == [[9], [8]]
    assert out["builders"] == [{"kind": "apple", "running": [], "queued": 1, "cancelled_total": 4}]
