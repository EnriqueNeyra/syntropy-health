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
    return {"state": "open", "draft": False, "labels": [], "mergeable": True, "body": "", "number": 9, "created_at": "2026-12-21T10:00:00Z", "auto_merge": None, "base": {"ref": "main", "sha": "c" * 40}, "user": {"login": "EnriqueNeyra"},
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
    ({"labels": [{"name": "Needs Owner"}]}, "passed", GREEN, "owner's yes"),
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
    hub = Hub({"pulls/9/merge": {"sha": "b" * 40}, "issues/9": {}, "pulls/9": _pull(), "compare/main...": {"behind_by": 0}, f"commits/{'a' * 40}/check-runs": {"check_runs": GREEN},
               f"commits/{'a' * 40}/status": {"statuses": []}, "git/refs/": None})
    monkeypatch.setattr(land, "GitHub", lambda repository: hub)
    assert land.main([SITE, "9"]) == 0
    assert ("PUT", "pulls/9/merge", {"merge_method": "squash", "sha": "a" * 40}) in hub.asked
    for changes in ({"pulls/9": _pull(draft=True)}, {"compare/main...": {"behind_by": 1}},
                    {"pulls/9/files": [{"filename": "android/gradle/libs.versions.toml", "patch": "+x"}], "pulls/9": _pull(user={"login": "dependabot[bot]"})},
                    {"pulls/9": _pull(head={"sha": "a" * 40, "ref": "directory-refresh", "repo": {"full_name": SITE}})}):
        other = Hub(changes | {k: v for k, v in hub.answers.items() if k not in changes})
        monkeypatch.setattr(land, "GitHub", lambda repository, other=other: other)
        assert land.main([SITE, "9"]) == 1 and all(method == "GET" for method, _, _ in other.asked), changes
    assert land.main(["stranger/repository", "9"]) == 2


def test_what_only_has_to_wait_isnt_merged_either():
    waits = land.why_not(_pull(), "passed", GREEN, SITE, not_yet=("nobody", "it's been here since 21 December"))
    assert waits == "it's been here since 21 December"
    for changes, how, says in (({"mergeable": False}, "passed", "conflicts"), ({}, "failed", "a check failed"), ({}, "missing", "aren't done"), ({"draft": True}, "passed", "draft")):
        assert says in land.why_not(_pull(**changes), how, GREEN, SITE, not_yet=("nobody", "it's young")), "what someone has to do is said first"
    assert land.why_not(_pull(), "passed", GREEN, SITE, not_yet=("owner", "it adds 'x'")) == "it's the owner's to merge: it adds 'x'"


def test_each_check_that_counts_has_to_have_passed_and_all_are_read():
    phones = f"{land.SERVER}-mobile"
    pull = _pull(head={"sha": "a" * 40, "ref": "x", "repo": {"full_name": phones}})
    both = [{"name": n, "status": "completed", "conclusion": "success"} for n in ("CI passed", "Server's list")]
    assert land.why_not(pull, "passed", both, phones) == "" and "aren't done" in land.why_not(pull, "passed", both[:1], phones)
    with pytest.raises(Problem, match="more checks"):
        land.state(Hub({"commits/": {"check_runs": both, "total_count": 130}}), "a" * 40)
