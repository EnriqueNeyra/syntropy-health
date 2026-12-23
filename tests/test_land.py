"""Merging in the three repositories (scripts/land.py): only what passed."""
from __future__ import annotations

import pytest

from scripts import land
from scripts.issues.github import Problem

SITE = "EnriqueNeyra/syntropy-health-site"
GREEN = [{"name": "Site passed", "status": "completed", "conclusion": "success"}]


class Hub:
    """GitHub, with what each address answers."""

    def __init__(self, answers: dict | None = None):
        self.answers, self.asked = answers or {}, []

    def call(self, method, path, body=None):
        self.asked.append((method, path, body))
        for start, answer in self.answers.items():
            if path.startswith(start):
                return answer
        raise Problem("404")


def _pull(**changes) -> dict:
    return {"state": "open", "draft": False, "labels": [], "mergeable": True, "body": "", "user": {"login": "EnriqueNeyra"},
            "head": {"sha": "a" * 40, "ref": "a-branch", "repo": {"full_name": SITE}}} | changes


@pytest.mark.parametrize("changes, how, runs, says", [
    ({}, "passed", GREEN, ""),
    ({"user": {"login": "dependabot[bot]"}}, "passed", GREEN, ""),
    ({}, "unfinished", GREEN, "aren't done"),
    ({}, "missing", [], "aren't done"),
    ({}, "passed", [{"name": "Cloudflare Pages", "status": "completed", "conclusion": "success"}], "aren't done"),   # ours hasn't started
    ({}, "passed", [GREEN[0] | {"conclusion": "skipped"}], "aren't done"),
    ({}, "failed", [*GREEN, {"name": "Links", "status": "completed", "conclusion": "failure"}], "a check failed: Links"),
    ({"draft": True}, "passed", GREEN, "draft"),
    ({"labels": [{"name": "needs owner"}]}, "passed", GREEN, "owner's yes"),
    ({"labels": [{"name": "automatic fix"}]}, "passed", GREEN, "owner's yes"),
    ({"user": {"login": "stranger"}}, "passed", GREEN, "outside"),
    ({"head": {"sha": "a" * 40, "ref": "x", "repo": {"full_name": "stranger/syntropy-health-site"}}}, "passed", GREEN, "outside"),
    ({"head": {"sha": "a" * 40, "ref": "x", "repo": None}}, "passed", GREEN, "outside"),
    ({"mergeable": False}, "passed", GREEN, "conflicts"),
    ({"mergeable": None}, "passed", GREEN, "ask again"),
    ({"state": "closed", "merged_at": "2026-12-22T00:00:00Z"}, "passed", GREEN, "merged already"),
])
def test_only_what_passed_is_merged(changes, how, runs, says):
    said = land.why_not(_pull(**changes), how, runs, SITE)
    assert (said == "") if not says else says in said, said


def test_it_merges_the_very_commit_it_looked_at(monkeypatch, capsys):
    hub = Hub({"pulls/9/merge": {"sha": "b" * 40}, "pulls/9": _pull(), f"commits/{'a' * 40}/check-runs": {"check_runs": GREEN},
               f"commits/{'a' * 40}/status": {"statuses": []}, "git/refs/": None})
    monkeypatch.setattr(land, "GitHub", lambda repository: hub)
    assert land.main([SITE, "9"]) == 0
    assert ("PUT", "pulls/9/merge", {"merge_method": "squash", "sha": "a" * 40}) in hub.asked
    hub.answers["pulls/9"] = _pull(draft=True)
    hub.asked.clear()
    assert land.main([SITE, "9"]) == 1 and all(method == "GET" for method, _, _ in hub.asked)
    assert land.main(["stranger/repository", "9"]) == 2
