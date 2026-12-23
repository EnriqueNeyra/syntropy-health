"""Merging in the three repositories (scripts/land.py): only what passed, in the order each pull request asks for."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from scripts import land, phones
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


@pytest.mark.parametrize("changes, how, runs, needs, says", [
    ({}, "passed", GREEN, [], ""),
    ({"user": {"login": "dependabot[bot]"}}, "passed", GREEN, [], ""),
    ({}, "unfinished", GREEN, [], "aren't done"),
    ({}, "missing", [], [], "aren't done"),
    ({}, "passed", [{"name": "Cloudflare Pages", "status": "completed", "conclusion": "success"}], [], "aren't done"),   # ours hasn't started
    ({}, "passed", [GREEN[0] | {"conclusion": "skipped"}], [], "aren't done"),
    ({}, "failed", [*GREEN, {"name": "Links", "status": "completed", "conclusion": "failure"}], [], "a check failed: Links"),
    ({}, "passed", GREEN, ["server 1.10.0, and people have 1.9.4"], "needs server 1.10.0"),
    ({"draft": True}, "passed", GREEN, [], "draft"),
    ({"labels": [{"name": "needs owner"}]}, "passed", GREEN, [], "owner's yes"),
    ({"labels": [{"name": "automatic fix"}]}, "passed", GREEN, [], "owner's yes"),
    ({"user": {"login": "stranger"}}, "passed", GREEN, [], "outside"),
    ({"head": {"sha": "a" * 40, "ref": "x", "repo": {"full_name": "stranger/syntropy-health-site"}}}, "passed", GREEN, [], "outside"),
    ({"head": {"sha": "a" * 40, "ref": "x", "repo": None}}, "passed", GREEN, [], "outside"),
    ({"mergeable": False}, "passed", GREEN, [], "conflicts"),
    ({"mergeable": None}, "passed", GREEN, [], "ask again"),
    ({"state": "closed", "merged_at": "2026-12-22T00:00:00Z"}, "passed", GREEN, [], "merged already"),
])
def test_only_what_passed_is_merged(changes, how, runs, needs, says):
    said = land.why_not(_pull(**changes), how, runs, needs, SITE)
    assert (said == "") if not says else says in said, said


@pytest.mark.parametrize("line, waits", [
    ("Needs: EnriqueNeyra/syntropy-health#1", ""),
    ("Needs: https://github.com/EnriqueNeyra/syntropy-health/pull/1", ""),
    ("- needs: EnriqueNeyra/syntropy-health#2", "isn't merged"),
    ("Needs: EnriqueNeyra/syntropy-health-mobile#3", "can't be seen from here"),
    ("Needs: server 1.9.4", ""), ("Needs: server v1.9", ""), ("Needs: server 1.10.0", "people have 1.9.4"),
    ("Needs: iphone 2.2.0", ""), ("Needs: iPhone 2.10", "people have 2.2.0"),
    ("Needs: a holiday", "can't read"),          # said, rather than merged as if nothing was asked
    ("It needs: nothing", ""), ("", ""),
])
def test_what_a_pull_request_waits_for(monkeypatch, line, waits):
    monkeypatch.setattr(phones, "in_the_app_store", lambda: ("2.2.0", datetime.now(UTC)))
    monkeypatch.setattr(land, "offered", lambda: "1.9.4")
    hub = Hub({"/repos/EnriqueNeyra/syntropy-health/pulls/1": {"merged_at": "2026-12-22T00:00:00Z"},
               "/repos/EnriqueNeyra/syntropy-health/pulls/2": {"merged_at": None}})
    found = land.waits_for(f"What it does.\r\n\r\n{line}\r\n\r\nMore.", hub)
    assert (found == []) if not waits else (len(found) == 1 and waits in found[0]), found


def test_where_the_api_says_nothing_mains_history_does(monkeypatch):
    log = "A change (#12)\nMerge pull request #7 from EnriqueNeyra/x\nAbout (#99) and more\n"
    monkeypatch.setattr(land.subprocess, "run", lambda *a, **k: type("Done", (), {"stdout": log})())
    assert [n for n in (1, 7, 12, 99) if land.merged(land.SERVER, n, Hub())] == [7, 12]
    with pytest.raises(Problem):
        land.merged(f"{land.SERVER}-mobile", 12, Hub())


def test_a_store_that_cant_be_asked_holds_it(monkeypatch):
    def broken():
        raise OSError("no network")
    monkeypatch.setattr(phones, "in_the_app_store", broken)
    assert "couldn't be looked up" in land.waits_for("Needs: iphone 2.2.0", Hub())[0]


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
