"""A squash merge GitHub answers 500 is tried once more with ShipOps' own commit message."""
import pytest

from shipops import github


def make(fail_first):
    g = github.GitHub("1", "k", "example-org")
    calls = []

    def api(method, path, body=None):
        calls.append((method, path, body))
        if method == "GET":
            return {"title": "Big change", "commits": 120}
        if fail_first and len([c for c in calls if c[0] == "PUT"]) == 1:
            raise github.GitHubError(f"PUT {path} -> {fail_first}: boom")
        return {"merged": True}
    g.api = api
    return g, calls


def test_500_retries_with_own_message():
    g, calls = make(500)
    assert g.merge("app", 7, "abc")["merged"]
    put = [c for c in calls if c[0] == "PUT"][-1][2]
    assert put["commit_title"] == "Big change (#7)" and "120 commits" in put["commit_message"] and put["sha"] == "abc"


def test_other_errors_raise():
    g, _ = make(409)
    with pytest.raises(github.GitHubError):
        g.merge("app", 7, "abc")
    g, calls = make(None)
    assert g.merge("app", 7, "abc")["merged"] and len(calls) == 1


def test_rebase_keeps_authors_and_falls_back_to_squash_on_405():
    g, calls = make(None)
    out = g.merge("app", 7, "abc", "rebase")
    assert out["merged"] and out["method"] == "rebase" and calls[0][2] == {"sha": "abc", "merge_method": "rebase"}
    g, calls = make(405)                      # e.g. merge commits in the branch: cannot be rebased
    out = g.merge("app", 7, "abc", "rebase")
    assert out["merged"] and out["method"] == "squash" and [c[2]["merge_method"] for c in calls] == ["rebase", "squash"]
    g, _ = make(409)                          # head changed: never fall back
    with pytest.raises(github.GitHubError):
        g.merge("app", 7, "abc", "rebase")
