"""scripts/latest_here.py: the maintainer's Mac on what's on main. No app is built or run: what matters is when it installs, and that a
version that doesn't come up leaves the one before it."""
import json
import plistlib
import subprocess
import sys

import pytest

from scripts import latest_here

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="it's for a Mac")


def _app(path, commit="", version="1.2.3"):
    (path / "Contents").mkdir(parents=True)
    with open(path / "Contents/Info.plist", "wb") as file:
        plistlib.dump({"CFBundleShortVersionString": version, **({"SyntropyCommit": commit} if commit else {})}, file)
    return path


class _Mac(latest_here.Mac):
    """A Mac whose app opens and answers, except for the versions in `broken`."""

    def __init__(self, tmp_path, broken=(), stubborn=False):
        super().__init__(_app(tmp_path / "Applications/Syntropy Health.app"), tmp_path / "data")
        self.data.mkdir()
        (self.data / "syntropy.db").write_text("records")
        self.broken, self.stubborn, self.running, self.opened = broken, stubborn, True, []

    def pids(self):
        return [1] if self.running else []

    def window_open(self):
        return False

    def works(self):
        return self.running

    def quit(self):
        if self.stubborn:
            raise latest_here.Stop("the app didn't quit when asked, so it was left alone")
        self.running = False

    def end(self):
        self.running = False

    def open(self, window):
        self.opened.append(latest_here.installed(self.app))
        self.running = self.opened[-1] not in self.broken


def _swap(mac, tmp_path):
    time = iter(range(100000))
    latest_here.swap(mac, _app(tmp_path / "built/Syntropy Health.app", "a" * 40), tmp_path / "before", "aaaaaaaa", next_version="1.2.4", tick=0,
                     starting=50, clock=lambda: next(time))


def _around(mac):
    return sorted(p.name for p in mac.app.parent.iterdir())


def test_a_version_that_comes_up_takes_the_apps_place(tmp_path):
    mac = _Mac(tmp_path)
    _swap(mac, tmp_path)
    assert latest_here.installed(mac.app) == "a" * 40 and mac.running
    assert _around(mac) == ["Syntropy Health.app"]
    assert [f.read_text() for f in (tmp_path / "before").rglob("syntropy.db")] == ["records"]
    assert not (mac.data / "updates").exists()


def test_one_that_does_not_is_taken_back(tmp_path):
    mac = _Mac(tmp_path, broken=["a" * 40])
    with pytest.raises(latest_here.TakenBack):
        _swap(mac, tmp_path)
    assert mac.opened == ["a" * 40, "v1.2.3"] and mac.running
    assert latest_here.installed(mac.app) == "v1.2.3" and _around(mac) == ["Syntropy Health.app"]
    # What the app that's back reads as it starts, to put its database back as well (desktop/updater.py, review_last_attempt).
    attempt, result = (json.loads((mac.data / "updates" / f"update-{name}.json").read_text()) for name in ("attempt", "result"))
    assert attempt["version"] == "1.2.4" and result["outcome"] == "rolled-back"


def test_an_app_that_will_not_quit_is_left_alone(tmp_path):
    mac = _Mac(tmp_path, stubborn=True)
    with pytest.raises(latest_here.Stop, match="didn't quit"):
        _swap(mac, tmp_path)
    assert mac.running and not mac.opened and latest_here.installed(mac.app) == "v1.2.3" and _around(mac) == ["Syntropy Health.app"]


def test_a_copy_that_cannot_be_made_leaves_the_app_as_it_was(tmp_path, monkeypatch):
    mac = _Mac(tmp_path)

    def full(*_):
        raise latest_here.Stop("cp failed: No space left on device")
    monkeypatch.setattr(latest_here, "keep_copy", full)
    with pytest.raises(latest_here.Stop, match="No space"):
        _swap(mac, tmp_path)
    assert mac.running and mac.opened == ["v1.2.3"] and _around(mac) == ["Syntropy Health.app"]


def test_only_the_last_few_copies_are_kept(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data/syntropy.db").write_text("records")
    for name in "abcde":
        latest_here.keep_copy(tmp_path / "data", tmp_path / "before", name)
    assert [p.name[-1] for p in sorted((tmp_path / "before").iterdir())] == ["c", "d", "e"]


def test_it_only_ever_moves_forward(tmp_path):
    def git(*command):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *command], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    commits = []
    for n in range(3):
        git("commit", "-q", "--allow-empty", "-m", str(n))
        commits.append(git("rev-parse", "HEAD"))
    git("tag", "v1.2.3", commits[1])
    assert latest_here.moves_on(tmp_path, "v1.2.3", commits[2])
    assert not latest_here.moves_on(tmp_path, "v1.2.3", commits[1])
    assert not latest_here.moves_on(tmp_path, "v1.2.3", commits[0])


@pytest.mark.parametrize("window_open, idle, now", [(False, 0, True), (True, 60, False), (True, 3600, True)])
def test_nobody_is_interrupted(window_open, idle, now):
    assert latest_here.quiet(window_open, idle) is now


def _look(monkeypatch, tmp_path, swap):
    monkeypatch.setattr(latest_here, "PLACE", tmp_path)
    monkeypatch.setattr(latest_here, "passed", lambda: "b" * 40)
    monkeypatch.setattr(latest_here, "installed", lambda app: "v1.2.3")
    monkeypatch.setattr(latest_here, "moves_on", lambda *_: True)
    monkeypatch.setattr(latest_here, "build", lambda *_: tmp_path)
    monkeypatch.setattr(latest_here, "waits", lambda *_: "")
    monkeypatch.setattr(latest_here, "try_out", lambda *_: None)
    monkeypatch.setattr(latest_here, "run", lambda *_, **__: "1.2.3")
    monkeypatch.setattr(latest_here.subprocess, "run", lambda *_, **__: None)
    monkeypatch.setattr(latest_here, "swap", swap)


def test_one_that_was_taken_back_is_not_tried_again(tmp_path, monkeypatch):
    def swap(*_, **__):
        raise latest_here.TakenBack("it closed")
    _look(monkeypatch, tmp_path, swap)
    with pytest.raises(latest_here.Stop):
        latest_here.look()
    assert "waits for the next" in latest_here.look()


def test_one_that_could_not_be_put_in_place_gets_three_tries(tmp_path, monkeypatch):
    def swap(*_, **__):
        raise latest_here.Stop("the app didn't quit")
    _look(monkeypatch, tmp_path, swap)
    for _ in range(3):
        with pytest.raises(latest_here.Stop):
            latest_here.look()
    assert "waits for the next" in latest_here.look()
