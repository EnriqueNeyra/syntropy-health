"""scripts/mac_tests.py runs pull requests on the owner's own Mac, so what it refuses matters most."""
from __future__ import annotations

import copy
import os
import signal
import sys
import threading
import time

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


@pytest.fixture
def told(monkeypatch):
    """What GitHub is told, without telling it."""
    said = []

    def call(self, method, path, body=None):
        if method == "GET":
            return OURS
        said.append((body["state"], body["description"]))
    monkeypatch.setattr(mac_tests.GitHub, "call", call)
    kept = {s: signal.getsignal(s) for s in (signal.SIGTERM, getattr(signal, "SIGHUP", signal.SIGTERM))}
    yield said
    for which, handler in kept.items():
        signal.signal(which, handler)


@pytest.mark.skipif(os.name == "nt", reason="it's for the Mac")
def test_a_stopped_run_says_so_and_leaves_nothing_running(told, monkeypatch, tmp_path):
    ran = tmp_path / "ran"
    program = f"import os, time; open({str(ran)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
    monkeypatch.setattr(mac_tests, "tried", lambda sha: mac_tests.run([sys.executable, "-c", program], tmp_path, dict(os.environ)))

    def stop_it():
        while not (ran.exists() and ran.read_text()):
            time.sleep(0.05)
        os.kill(os.getpid(), signal.SIGTERM)
    threading.Thread(target=stop_it, daemon=True).start()
    assert mac_tests.main(1) == 1
    assert [state for state, _ in told] == ["pending", "error"] and "Stopped" in told[-1][1]
    with pytest.raises(ProcessLookupError):
        os.kill(int(ran.read_text()), 0)


@pytest.mark.skipif(os.name == "nt", reason="it's for the Mac")
def test_what_couldnt_be_run_isnt_left_pending(told, monkeypatch):
    def broken(sha):
        raise mac_tests.subprocess.CalledProcessError(128, "git")
    monkeypatch.setattr(mac_tests, "tried", broken)
    assert mac_tests.main(1) == 1 and told[-1] == ("error", "Couldn't be run")
