"""scripts/latest_here.py: the maintainer's Mac on what's on main. No app is built or run: what matters is when it installs, and that a
version that doesn't come up leaves the one before it."""
import plistlib
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("fcntl", reason="it's for a Mac")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
import updater  # noqa: E402

from app.services import updates  # noqa: E402
from scripts import latest_here  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="it's for a Mac")


def _app(path, commit="", version="1.2.3"):
    (path / "Contents").mkdir(parents=True)
    with open(path / "Contents/Info.plist", "wb") as file:
        plistlib.dump({"CFBundleShortVersionString": version, **({"SyntropyCommit": commit} if commit else {})}, file)
    return path


class _Mac(latest_here.Mac):
    """A Mac whose app opens and answers, except for the versions in `broken`. As it starts it does what the real one does with an
    update that was under way (desktop/updater.py), which is where the old app was once thrown away too early."""

    def __init__(self, tmp_path, monkeypatch, broken=(), stubborn=False):
        super().__init__(_app(tmp_path / "Applications/Syntropy Health.app"), tmp_path / "data")
        self.data.mkdir()
        self.db = self.data / "syntropy.db"
        self.db.write_text("records")
        self.broken, self.stubborn, self.running, self.opened, self.window = broken, stubborn, True, [], False
        self.patch = monkeypatch
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(updater.Updater, "_bundle", staticmethod(lambda: self.app))
        monkeypatch.setattr(updater, "_restore_database", lambda since: self.db.write_text("records") and None)
        monkeypatch.setattr(updater.updates, "note_failed_update", lambda *_: None)
        monkeypatch.setattr(updater.updates, "clear_failed_update", lambda: None)
        monkeypatch.setattr(updater.updates, "set_progress", lambda *_: None)

    def pids(self):
        return [1] if self.running else []

    def window_open(self):
        return self.window

    def works(self):
        return self.running

    def quit(self):
        if self.stubborn:
            raise latest_here.Stop("the app didn't quit when asked, so it was left alone")
        self.running = False

    def end(self):
        self.running = False

    def open(self, window):
        self.window = window
        self.opened.append(latest_here.installed(self.app))
        with open(self.app / "Contents/Info.plist", "rb") as file:
            version = plistlib.load(file)["CFBundleShortVersionString"]
        self.patch.setattr(updater.updates, "is_newer", lambda latest: updates.version_tuple(latest) > updates.version_tuple(version))
        updater.review_last_attempt(self.data / "updates")
        if self.opened[-1] == NEW:
            self.db.write_text("upgraded")
        self.running = self.opened[-1] not in self.broken
        if self.running and (self.opened[-1] == NEW or self.db.read_text() == "records"):      # else it says its data is too new, and stays
            updater.started_fine(self.data / "updates")


NEW = "a" * 40


def _built(tmp_path, version="1.2.3"):
    return _app(tmp_path / "built/Syntropy Health.app", NEW, version)


def _watch():
    time = iter(range(100000))
    return dict(tick=0, starting=50, clock=lambda: next(time))


def _swap(mac, tmp_path, version="1.2.3", **more):
    latest_here.swap(mac, tmp_path / "built/Syntropy Health.app", tmp_path / "place", NEW, version=version, **_watch(), **more)


def _around(mac):
    return sorted(p.name for p in mac.app.parent.iterdir())


@pytest.mark.parametrize("version", ["1.2.3", "1.2.4"])
def test_a_version_that_comes_up_takes_the_apps_place(tmp_path, monkeypatch, version):
    mac = _Mac(tmp_path, monkeypatch)
    _built(tmp_path, version)
    _swap(mac, tmp_path, version)
    assert latest_here.installed(mac.app) == NEW and mac.running and mac.opened == [NEW]
    assert _around(mac) == ["Syntropy Health.app"] and [p.name for p in (tmp_path / "place").iterdir()] == ["before"]
    assert [f.read_text() for f in (tmp_path / "place/before").rglob("syntropy.db")] == ["records"]
    assert list((mac.data / "updates").iterdir()) == []


@pytest.mark.parametrize("version", ["1.2.3", "1.2.4"])
def test_one_that_does_not_is_taken_back_with_its_database(tmp_path, monkeypatch, version):
    mac = _Mac(tmp_path, monkeypatch, broken=[NEW])
    _built(tmp_path, version)
    with pytest.raises(latest_here.TakenBack, match="closed as soon"):
        _swap(mac, tmp_path, version)
    assert mac.opened == [NEW, "v1.2.3"] and mac.running and mac.db.read_text() == "records"
    assert latest_here.installed(mac.app) == "v1.2.3" and _around(mac) == ["Syntropy Health.app"]


class Cut(BaseException):
    """The Mac was shut down here."""


@pytest.mark.parametrize("since", ["nothing", "closed", "opened at login"])
@pytest.mark.parametrize("broken", [(), (NEW,)])
def test_cut_off_anywhere_the_next_look_puts_it_right(tmp_path, monkeypatch, broken, since):
    """At every step that changes something, and once more at every step of putting it right."""
    left = [0]

    def cutting(real):
        def step(*args, **kwargs):
            if left[0] == 0:
                raise Cut
            left[0] -= 1
            return real(*args, **kwargs)
        return step

    def cut(patch, after):
        left[0] = after
        for where, names in ((latest_here.Path, ("rename", "replace", "write_text", "unlink")), (latest_here, ("clear", "run", "keep_copy", "put")),
                             (_Mac, ("quit", "end", "open"))):
            for name in names:
                patch.setattr(where, name, cutting(getattr(where, name)))

    def attempt(do, after):
        """Whether it was cut off."""
        with monkeypatch.context() as patch:
            cut(patch, after)
            try:
                do()
            except Cut:
                return True
            except latest_here.TakenBack:
                pass
            return False

    tried = 0
    for first in range(200):
        for second in range(200):
            folder = tmp_path / f"{first}-{second}"
            folder.mkdir()
            mac = _Mac(folder, monkeypatch, broken=broken)
            _built(folder)
            cut_off = attempt(lambda: _swap(mac, folder), first)
            if cut_off and since != "nothing" and not (folder / "place/swap-done").exists():
                mac.running = False             # it was a shutdown, so the app is closed as well (once it's done, that's as it should be)
                if since == "opened at login" and mac.app.exists():
                    mac.open(False)
            began = (folder / "place/swap-forward").exists()
            again = cut_off and attempt(lambda: latest_here.settle(mac, folder / "place", **_watch()), second)
            try:
                latest_here.settle(mac, folder / "place", **_watch())
            except latest_here.TakenBack:
                pass
            tried += 1
            now, where = latest_here.installed(mac.app), (first, second, mac.opened, _around(mac))
            assert now in ("v1.2.3", NEW), where
            assert mac.db.read_text() == ("upgraded" if now == NEW else "records"), where
            if broken:
                assert now == "v1.2.3", where
            assert mac.running or not began or (now == NEW and latest_here.started(mac)), where
            assert not any(".before" in name or ".bad" in name for name in _around(mac)), where
            if not again:
                break
        if not cut_off:
            break
    assert first > 15 and tried > 100, (first, tried)


def test_one_that_started_is_never_taken_back(tmp_path, monkeypatch):
    """Quit by somebody, or not answering, right after: what was saved with it since would be put aside."""
    mac = _Mac(tmp_path, monkeypatch)
    _built(tmp_path)
    mac.works = lambda: False
    start = mac.open

    def open_and_quit(window):
        start(window)
        mac.running = False
    mac.open = open_and_quit
    _swap(mac, tmp_path)
    assert latest_here.installed(mac.app) == NEW and mac.db.read_text() == "upgraded" and mac.opened == [NEW]


@pytest.mark.parametrize("stage", ["swap-forward", "swap-back"])
@pytest.mark.parametrize("state", ["", "{}", "[]", None])
def test_a_damaged_note_does_not_keep_the_app_away(tmp_path, monkeypatch, stage, state):
    mac = _Mac(tmp_path, monkeypatch)
    folder = tmp_path / "place" / stage
    folder.mkdir(parents=True)
    if state is not None:
        (folder / "state.json").write_text(state)
    mac.running = False
    mac.app.rename(latest_here.beside(mac.app)[1])       # cut off between the two renames
    try:
        latest_here.settle(mac, tmp_path / "place", **_watch())
    except latest_here.TakenBack:
        assert stage == "swap-back"
    assert mac.running and _around(mac) == ["Syntropy Health.app"] and list((tmp_path / "place").iterdir()) == []


def test_an_app_that_will_not_quit_is_left_alone(tmp_path, monkeypatch):
    mac = _Mac(tmp_path, monkeypatch, stubborn=True)
    _built(tmp_path)
    with pytest.raises(latest_here.Stop, match="didn't quit"):
        _swap(mac, tmp_path)
    assert mac.running and not mac.opened and latest_here.installed(mac.app) == "v1.2.3" and _around(mac) == ["Syntropy Health.app"]


def test_a_copy_that_cannot_be_made_leaves_the_app_as_it_was(tmp_path, monkeypatch):
    mac = _Mac(tmp_path, monkeypatch)
    _built(tmp_path)

    def full(*_):
        raise latest_here.Stop("cp failed: No space left on device")
    monkeypatch.setattr(latest_here, "keep_copy", full)
    with pytest.raises(latest_here.Stop, match="No space"):
        _swap(mac, tmp_path)
    assert mac.running and mac.opened == ["v1.2.3"] and _around(mac) == ["Syntropy Health.app"]


def test_it_makes_way_for_somebody_who_comes_back_and_for_the_apps_own_update(tmp_path, monkeypatch):
    mac = _Mac(tmp_path, monkeypatch)
    _built(tmp_path)
    with pytest.raises(latest_here.Wait, match="window"):
        _swap(mac, tmp_path, still=lambda: "the window is closed")
    (mac.data / "updates/update-attempt.json").write_text("{}")
    with pytest.raises(latest_here.Wait, match="own update"):
        _swap(mac, tmp_path)
    assert mac.running and not mac.opened and _around(mac) == ["Syntropy Health.app"]


def test_a_slow_start_gets_a_last_look(tmp_path, monkeypatch):
    mac = _Mac(tmp_path, monkeypatch)
    (mac.data / "updates").mkdir()
    (mac.data / "updates/update-attempt.json").write_text("{}")
    late = iter([0, 100, 200, 300, 400])
    assert latest_here.came_up(mac, starting=50, tick=0, clock=lambda: next(late)) == ""
    mac.works = lambda: False
    assert "too long" in latest_here.came_up(mac, starting=50, tick=0, clock=iter([0, 100]).__next__)


def test_only_the_last_copies_are_kept_and_not_for_long(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data/syntropy.db").write_text("records")
    before = tmp_path / "before"
    for name in "abcd":
        latest_here.keep_copy(tmp_path / "data", before, name)
    assert [p.name[-1] for p in sorted(before.iterdir())] == ["c", "d"]
    latest_here.drop_copies(before, now=time.time() + latest_here.KEPT + 60)
    assert list(before.iterdir()) == []


def test_it_only_ever_moves_forward(tmp_path):
    def git(*command):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *command], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    commits = []
    for n in range(3):
        git("commit", "-q", "--allow-empty", "-m", str(n))
        commits.append(git("rev-parse", "HEAD"))
    git("tag", "v1.2.3", commits[1])
    git("update-ref", "refs/remotes/origin/main", commits[2])
    assert latest_here.moves_on(tmp_path, "v1.2.3", commits[2])
    assert not latest_here.moves_on(tmp_path, "v1.2.3", commits[1])
    assert not latest_here.moves_on(tmp_path, "v1.2.3", commits[0])
    git("update-ref", "refs/remotes/origin/main", commits[1])
    assert not latest_here.moves_on(tmp_path, commits[0], commits[2])        # it isn't on main any more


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
    monkeypatch.setattr(latest_here.subprocess, "Popen", lambda *_, **__: None)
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
