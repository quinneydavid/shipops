"""The readings behind the front line: a week of finished checks, and pull requests with a merge conflict."""
from contextlib import closing
import json
import sqlite3
import time

import pytest
from starlette.testclient import TestClient

from shipops import config, dashboard, pipeline, registry, settings_view, tv, tvfeed, tvjournal

NOW = 2_000_000.


@pytest.fixture
def reg(tmp_path):
    r = registry.Registry(tmp_path / "lab.db")
    yield r
    r.db.close()


def poll(reg, pipes, at=NOW, names=("alpha", "beta")):
    feed = tvjournal.publish(tvfeed.Journal(), at, None, [{"name": n} for n in names], pipes, reg, {"health": {}}, None, [])
    return feed["environment"].get("ci_week")


def ended(state, sha, at=NOW - 60):
    return {"stages": {"ci": state}, "sha": sha, "ci_finished": at}


def test_week_counts_each_commit_once_by_its_last_result(reg):
    for i in range(4):
        assert poll(reg, {"alpha": ended("passed", f"a{i}")}) is None, "a few commits are no trend"
    assert poll(reg, {"beta": ended("failed", "b0")}) == {"passed": 4, "failed": 1}
    assert poll(reg, {"beta": ended("failed", "b0")}) == {"passed": 4, "failed": 1}
    # The same short commit in another project is another commit. A rerun replaces its own result only.
    assert poll(reg, {"beta": ended("failed", "a0")}) == {"passed": 4, "failed": 2}
    assert poll(reg, {"beta": ended("passed", "b0", NOW - 30)}) == {"passed": 5, "failed": 1}
    assert poll(reg, {"beta": ended("failed", "b0", NOW - 50)}) == {"passed": 5, "failed": 1}, "an older result came back"
    # A missing or unfinished reading changes nothing.
    for pipe in ({}, {"stages": {"ci": "running"}, "sha": "c"}, ended("running", "c"), ended("passed", ""),
                 ended("passed", "c", None), ended("passed", "c", NOW + 5), ended("passed", "c", True),
                 ended("failed", "c", NOW - tv.CI_WEEK)):
        assert poll(reg, {"alpha": pipe}) == {"passed": 5, "failed": 1}


def test_week_drops_old_results_and_retired_projects(reg):
    poll(reg, {"alpha": ended("failed", "old", NOW - tv.CI_WEEK + 10)})
    for i in range(5):
        poll(reg, {"beta": ended("passed", f"b{i}")})
    assert poll(reg, {}) == {"passed": 5, "failed": 1}
    assert poll(reg, {}, names=("beta",)) == {"passed": 5, "failed": 0}
    assert poll(reg, {}, NOW + 20) == {"passed": 5, "failed": 0}
    with closing(sqlite3.connect(str(reg.path) + ".tv-cache")) as cache:
        rows = cache.execute("SELECT id FROM ci_results").fetchall()
    assert len(rows) == 5 and all(len(r[0]) == 64 for r in rows), "only digests are stored"


@pytest.mark.parametrize("pair", [(True, 9), (9, None), (-1, 9), (2.5, 9), (2, 2), ("9", 9), (2**53, 9)])
def test_week_fails_closed(pair):
    assert tv.ci_week(*pair) is None


def test_no_week_without_the_shared_cache():
    feed = tvjournal.publish(tvfeed.Journal(), NOW, None, [{"name": "alpha"}], {"alpha": ended("passed", "a")},
                             None, {"health": {}}, None, [])
    assert "ci_week" not in feed["environment"]


def test_conflict_count_is_validated_and_expires():
    pipe = {"stages": {}, "conflicts": 2, "updated": 1000, "conflict_checks": {"7": "private"}}
    assert tv.project({"pipeline": pipe}, 1100) == {"pipeline": {}, "prs_conflicted": 2}
    assert tv.project({"pipeline": dict(pipe, conflicts=0)}, 1100)["prs_conflicted"] == 0
    assert "prs_conflicted" not in tv.project({"pipeline": pipe}, 1000 + tv.READING_TTL)
    assert "prs_conflicted" not in tv.project({"prs_conflicted": 4}, 1100)
    for bad in (None, True, -1, 1.5, "2", [1]):
        assert "prs_conflicted" not in tv.project({"pipeline": dict(pipe, conflicts=bad)}, 1100)


class GH:
    def __init__(self, **states):
        self.states, self.calls = states, []

    def pr(self, repo, number):
        self.calls.append(number)
        state = self.states[f"n{number}"]
        if isinstance(state, Exception):
            raise state
        return {"mergeable": state, "head": {"sha": f"h{number}"}}


def pull(number, state="open", base="main"):
    return {"number": number, "state": state, "head": {"sha": f"h{number}"}, "base": {"ref": base}}


def test_conflicts_are_read_once_per_pair_of_commits():
    gh = GH(n1=False, n2=True, n3=False)
    pulls = [pull(1), pull(2), pull(3, "closed"), pull(4, base="release")]
    read = lambda main, prev, at: pipeline.collect_conflicts(gh, "demo", "main", pulls, main, prev, at)
    first = read("m1", None, 100)
    assert first["conflicts"] == 1 and gh.calls == [1, 2]
    again = read("m1", first, 160)
    assert again == first and gh.calls == [1, 2], "asked again for the same commits"
    gh.states["n1"] = True
    assert read("m2", again, 220)["conflicts"] == 0 and gh.calls == [1, 2, 1, 2]
    read("m1", first, 100 + pipeline.CONFLICT_RECHECK)
    assert gh.calls == [1, 2] * 3


def test_an_unknown_merge_state_is_never_zero():
    assert pipeline.collect_conflicts(GH(), "demo", "main", [], "m")["conflicts"] == 0
    # GitHub answers null while it computes. The known answer is kept for the next poll.
    gh = GH(n1=False, n2=None)
    first = pipeline.collect_conflicts(gh, "demo", "main", [pull(1), pull(2)], "m", None, 100)
    assert first["conflicts"] is None and set(first["conflict_checks"]) == {"1"}
    gh.states["n2"] = False
    second = pipeline.collect_conflicts(gh, "demo", "main", [pull(1), pull(2)], "m", first, 160)
    assert second["conflicts"] == 2 and gh.calls == [1, 2, 2]
    assert pipeline.collect_conflicts(GH(n1=RuntimeError("private")), "demo", "main", [pull(1)], "m")["conflicts"] is None
    # An answer about an older head says nothing about the listed commit.
    moved = dict(pull(1), head={"sha": "new"})
    assert pipeline.collect_conflicts(GH(n1=True), "demo", "main", [moved], "m")["conflicts"] is None


def test_feed_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "load", lambda: None)
    monkeypatch.setattr(settings_view.DoctorCache, "snapshot", lambda self: {})
    r = registry.Registry(tmp_path / "lab.db")
    r.create("alpha", state="active", extra={})
    now = time.time()

    class Client(GH):
        def repo_info(self, repo): return {"default_branch": "main"}
        def commit(self, repo, ref): return {"sha": "m" * 40 if ref == "main" else ref}
        def pulls(self, repo): return [pull(1)]
        def statuses(self, repo, sha): return []
        def check_runs(self, repo, sha):
            done = tv.datetime.fromtimestamp(now - 9, tv.timezone.utc).isoformat()
            return [{"name": "private", "status": "completed", "conclusion": "failure", "completed_at": done}]

    facts = pipeline.collect_github(Client(n1=False), "org/alpha")
    pipe = pipeline.build(facts)
    assert pipeline.summary(pipe)["conflicts"] == 1
    app = dashboard.build_app(str(r.path), pipeline_collect=lambda row, prev: pipe)
    with TestClient(app) as client:
        for _ in range(100):
            feed = client.get("/api/tv/feed").json()
            if "prs_conflicted" in feed["projects"][0]:
                break
            time.sleep(.02)
    assert feed["projects"][0]["prs_conflicted"] == 1
    assert "ci_week" not in feed["environment"]
    assert "private" not in json.dumps(feed) and "conflict_checks" not in json.dumps(feed)
    with closing(sqlite3.connect(str(r.path) + ".tv-cache")) as cache:
        assert cache.execute("SELECT project, passed FROM ci_results").fetchall() == [("alpha", 0)]
    r.db.close()
