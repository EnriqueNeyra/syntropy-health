"""scripts/mac_tests.py runs pull requests on the owner's own Mac, so what it refuses matters most."""
from __future__ import annotations

import copy

import pytest

from scripts import mac_tests
from scripts.issues.policy import OWNER

OURS = {"state": "open", "labels": [], "user": {"login": OWNER}, "head": {"sha": "a" * 40, "repo": {"full_name": mac_tests.SERVER}}}


def _changed(**changes) -> dict:
    return {**copy.deepcopy(OURS), **changes}


def test_the_owners_own_are_run():
    assert mac_tests.why_not(OURS) == ""


@pytest.mark.parametrize("pull", [
    _changed(state="closed"),
    _changed(user={"login": "someone-else"}),
    _changed(user={"login": "dependabot[bot]"}),
    _changed(user=None),
    _changed(labels=[{"name": "Automatic fix"}]),
    _changed(head={"sha": "a" * 40, "repo": {"full_name": "someone/syntropy-health"}}),
    _changed(head={"sha": "a" * 40, "repo": None}),
    _changed(head={"sha": "--upload-pack=x", "repo": {"full_name": mac_tests.SERVER}}),
])
def test_nothing_of_anyone_elses_is(pull, monkeypatch):
    assert mac_tests.why_not(pull)
    monkeypatch.setattr(mac_tests.GitHub, "call", lambda self, method, path, body=None: pull if method == "GET" else pytest.fail("it said something"))
    monkeypatch.setattr(mac_tests.subprocess, "run", lambda *a, **k: pytest.fail("it ran something"))
    assert mac_tests.main(1) == 2


def test_it_leaves_the_mac_room():
    assert mac_tests.workers(12, 1.5) == 6 and mac_tests.workers(12, 8.2) == 3 and mac_tests.workers(12, 40) == 2


def test_the_result_is_pytests_own():
    assert mac_tests.in_words("....\n5120 passed, 31 skipped, 4 warnings in 812.10s (0:13:32)\n") == "5120 passed, 31 skipped, 4 warnings"
    assert mac_tests.in_words("Killed") == "no summary"
