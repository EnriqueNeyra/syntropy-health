"""Keeps the app on the maintainer's own Mac at what's on main, to try it before it's released.

    python -m scripts.latest_here follow      start doing that: looks every ten minutes, from login on
    python -m scripts.latest_here stop        stop; the app stays as it is and gets releases again
    python -m scripts.latest_here now         look once, and install without waiting for a quiet moment
    python -m scripts.latest_here status      what's installed, what's on main, and how the last try went

Releases go out once a week (scripts/release.py). This builds main's newest commit that passed CI, in a checkout of its own, signed
with the maintainer's own certificate, so the app keeps its Keychain item and its place in the firewall. It then takes the
installed app's place, as the app's own updater does it (desktop/updater.py): once the window is closed, or nobody has touched the
Mac for half an hour. The database is copied first. If the new app doesn't come up, the one before it is put back, and it puts
its database back if the new one had upgraded it.

It holds somebody's real records, so only main is ever built: what's there was merged by the owner and has passed.
"""
from __future__ import annotations

import fcntl
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Optional

REPOSITORY = "EnriqueNeyra/syntropy-health"
RUNS = f"https://api.github.com/repos/{REPOSITORY}/actions/workflows/ci.yml/runs?branch=main&event=push&status=success&per_page=1"
LABEL = "io.syntropyhealth.latest-here"
SUPPORT = Path.home() / "Library/Application Support"
PLACE = SUPPORT / "Syntropy Health Latest"        # the checkout, the copies and the log
DATA = SUPPORT / "Syntropy Health"
APP = Path("/Applications/Syntropy Health.app")
AGENT = Path.home() / f"Library/LaunchAgents/{LABEL}.plist"
SIGNED = 'anchor apple generic and identifier "io.syntropyhealth.desktop" and certificate leaf[subject.OU] = "{team}"'
EVERY = 600                # seconds between looks
AWAY = 1800                # seconds with no key or click, when the window is open
STARTING = 1500            # seconds a new version gets, which may upgrade a database of several GB first (desktop/updater.py)
GONE = 20
TRIES = 3                  # for a version that couldn't be built or put in place, which may only have been the network
COPIES = 3                 # of the database, from before the last few installs


class Stop(Exception):
    """Nothing was changed, and why."""


class TakenBack(Stop):
    """It was installed and didn't come up, so the one before it is back."""


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}", flush=True)


def run(*command: str | Path, cwd: Optional[Path] = None, env: Optional[dict[str, str]] = None, timeout: float = 1800) -> str:
    done = subprocess.run([str(c) for c in command], cwd=cwd, env=os.environ | (env or {}), capture_output=True, text=True, timeout=timeout,
                          stdin=subprocess.DEVNULL)
    if done.returncode:
        raise Stop(f"{Path(str(command[0])).name} {command[1] if len(command) > 1 else ''} failed: {(done.stderr or done.stdout).strip()[-600:]}")
    return done.stdout.strip()


# ------------------------------------------------------------------ what's there, and what's wanted

def passed() -> str:
    """The newest commit on main that CI passed."""
    try:
        with urllib.request.urlopen(urllib.request.Request(RUNS, headers={"User-Agent": "latest-here"}), timeout=20) as answer:
            sha = json.load(answer)["workflow_runs"][0]["head_sha"]
    except (OSError, ValueError, KeyError, IndexError) as exc:
        raise Stop(f"GitHub didn't say what passed ({exc})") from exc
    if not re.fullmatch(r"[0-9a-f]{40}", str(sha)):
        raise Stop("GitHub's answer has no commit in it")
    return sha


def installed(app: Path) -> str:
    """The commit an app was built from here, or a release's tag."""
    try:
        with open(app / "Contents/Info.plist", "rb") as file:
            info = plistlib.load(file)
    except (OSError, plistlib.InvalidFileException) as exc:
        raise Stop(f"there's no app at {app}") from exc
    return info.get("SyntropyCommit") or f"v{info['CFBundleShortVersionString']}"


def moves_on(source: Path, old: str, new: str) -> bool:
    """Whether `new` comes after `old`. Never back: a database only goes forward."""
    def commit(name: str) -> str:
        return run("git", "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}", cwd=source)
    if commit(old) == commit(new):
        return False
    return subprocess.run(["git", "merge-base", "--is-ancestor", old, new], cwd=source, capture_output=True).returncode == 0


def quiet(window_open: bool, idle: float) -> bool:
    return not window_open or idle >= AWAY


# ------------------------------------------------------------------ building

def team_and_identity() -> tuple[str, str]:
    found = re.search(r'([0-9A-F]{40}) "Developer ID Application: .*\((\w{10})\)"', run("security", "find-identity", "-v", "-p", "codesigning"))
    if not found:
        raise Stop("this Mac has no Developer ID certificate to sign with")
    return found[2], found[1]


def build(source: Path, commit: str) -> Path:
    """The app for a commit, checked. Made once: it's still there if installing it has to wait."""
    app = source / "desktop/dist/Syntropy Health.app"
    team, identity = team_and_identity()
    if not app.exists() or installed(app) != commit:
        if not (source / "app/core/release_key.py").exists():
            raise Stop("app/core/release_key.py isn't in the checkout, and without it the app loses Syntropy's sign-ins (scripts/release_key.py)")
        say(f"building {commit[:8]}")
        run("git", "checkout", "--quiet", "--detach", commit, cwd=source)
        run("uv", "sync", "--quiet", "--frozen", "--extra", "desktop", cwd=source)
        shutil.rmtree(app, ignore_errors=True)
        run("desktop/build-mac.sh", cwd=source, env={"PYTHON": str(source / ".venv/bin/python"), "SIGN_ID": identity, "SYNTROPY_COMMIT": commit})
        if installed(app) != commit:
            raise Stop("the build doesn't say which commit it's from")
    run("codesign", "--verify", "--deep", "--strict", f"-R={SIGNED.format(team=team)}", app)
    return app


def answers(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as answer:
            said = json.load(answer)
        return said.get("service") == "syntropy-health" and said.get("status") == "ok"
    except (OSError, ValueError):
        return False


def try_out(app: Path, port: int = 8397) -> None:
    """Its server comes up, with data of its own."""
    with tempfile.TemporaryDirectory(prefix="latest-here-") as folder:
        env = os.environ | {"SYNTROPY_NO_DOTENV": "1", "SYNTROPY_DATA_DIR": folder, "SYNTROPY_KEY_FILE": f"{folder}/key", "SYNTROPY_KEY_STORE": "file",
                            "SYNTROPY_MDNS": "0", "SYNTROPY_SCHEDULER": "false", "SYNTROPY_NETWORK_PORT": str(port + 1)}
        server = subprocess.Popen([app / "Contents/MacOS/Syntropy Health", "serve", "--host", "127.0.0.1", "--port", str(port)], env=env,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(90):
                if server.poll() is not None:
                    break
                if answers(port):
                    return
                time.sleep(1)
            raise Stop("the new app's server doesn't start, tried with data of its own")
        finally:
            server.terminate()
            try:
                server.wait(20)
            except subprocess.TimeoutExpired:
                server.kill()


# ------------------------------------------------------------------ the Mac

class Mac:
    """The running app, asked and told from outside it."""

    def __init__(self, app: Path = APP, data: Path = DATA):
        self.app, self.data = app, data
        self.exe = str(app / "Contents/MacOS/Syntropy Health")

    def pids(self) -> list[int]:
        """The app itself: the same program also serves AI apps and the command line, and those have more in their command."""
        lines = run("ps", "-axo", "pid=,command=").splitlines()
        return [int(pid) for pid, _, command in (line.strip().partition(" ") for line in lines) if command.strip() in (self.exe, f"{self.exe} --background")]

    def window_open(self) -> bool:
        """The app is in the Dock while its window is open, and only in the menu bar once that's closed."""
        import AppKit
        apps = [AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid) for pid in self.pids()]
        return any(app and app.activationPolicy() == AppKit.NSApplicationActivationPolicyRegular for app in apps)

    def idle(self) -> float:
        import Quartz
        return Quartz.CGEventSourceSecondsSinceLastEventType(Quartz.kCGEventSourceStateCombinedSessionState, Quartz.kCGAnyInputEventType)

    def port(self) -> int:
        try:
            return int(json.loads((self.data / "desktop.json").read_text())["port"])
        except (OSError, ValueError, KeyError, TypeError):
            return 8000

    def works(self) -> bool:
        return bool(self.pids()) and answers(self.port())

    def quit(self) -> None:
        import AppKit
        for pid in self.pids():
            if app := AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid):
                app.terminate()
        for _ in range(120):
            if not self.pids():
                return
            time.sleep(0.5)
        raise Stop("the app didn't quit when asked, so it was left alone")

    def end(self) -> None:
        for pid in self.pids():
            try:
                os.kill(pid, 15)
            except ProcessLookupError:
                pass
        time.sleep(3)

    def open(self, window: bool) -> None:
        run("open", self.app) if window else run("open", "-g", self.app, "--args", "--background")


def keep_copy(data: Path, copies: Path, name: str) -> None:
    """The database as it is now. A clone: it's made at once and takes no room until the two differ."""
    folder = copies / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    folder.mkdir(parents=True, mode=0o700)
    for file in sorted(data.glob("syntropy.db*")):
        if file.name in ("syntropy.db", "syntropy.db-wal"):
            run("cp", "-c", "-p", file, folder / file.name)
    for old in sorted(p for p in copies.iterdir() if p.is_dir())[:-COPIES]:
        shutil.rmtree(old)


def swap(mac: Mac, new: Path, copies: Path, name: str, *, next_version: str, starting: float = STARTING, tick: float = 2,
         clock: Callable[[], float] = time.time) -> None:
    """Puts `new` where the app is, and the old one back if it doesn't come up."""
    staged, old = mac.app.with_name(f".{mac.app.name}.update"), mac.app.with_name(f".{mac.app.name}.old")
    for left in (staged, old):
        shutil.rmtree(left, ignore_errors=True)
    run("ditto", new, staged)
    window, began = mac.window_open(), clock()
    try:
        mac.quit()
        keep_copy(mac.data, copies, name)
        mac.app.rename(old)
    except (Stop, OSError):
        shutil.rmtree(staged, ignore_errors=True)
        if not mac.pids():
            mac.open(window)
        raise
    try:
        staged.rename(mac.app)
        mac.open(window)
        why = came_up(mac, starting, tick, clock)
    except (Stop, OSError) as exc:
        why = str(exc)
    if not why:
        shutil.rmtree(old, ignore_errors=True)
        return
    mac.end()
    shutil.rmtree(mac.app, ignore_errors=True)
    old.rename(mac.app)
    # In the updater's words, so the app that's back puts its database back too if the new one had upgraded it (updater.review_last_attempt).
    updates = mac.data / "updates"
    updates.mkdir(exist_ok=True)
    (updates / "update-attempt.json").write_text(json.dumps({"version": next_version, "from": "main", "at": began}))
    (updates / "update-result.json").write_text(json.dumps({"outcome": "rolled-back", "detail": f"The version from main didn't start: {why}"[:400]}))
    mac.open(window)
    raise TakenBack(f"{name} was taken back: {why}")


def came_up(mac: Mac, starting: float, tick: float, clock: Callable[[], float]) -> str:
    """Nothing once it answers and goes on doing so, or what went wrong."""
    until, gone, well = clock() + starting, 0.0, 0
    while clock() < until:
        well = well + 1 if mac.works() else 0
        if well >= 3:
            return ""
        gone = 0 if mac.pids() else gone + tick
        if gone >= GONE:
            return "it closed as soon as it opened"
        time.sleep(tick)
    return "it took too long to start"


# ------------------------------------------------------------------ putting it together

def note(**what: object) -> None:
    file = PLACE / "last.json"
    file.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), **what}))


def last() -> dict:
    try:
        return json.loads((PLACE / "last.json").read_text())
    except (OSError, ValueError):
        return {}


def waits(mac: Mac, at_once: bool) -> str:
    """What installing has to wait for, or nothing."""
    if not mac.pids():
        return "the app is open"
    if not at_once and not quiet(mac.window_open(), mac.idle()):
        return "the window is closed"
    return "" if answers(mac.port()) else "the app answers"


def look(at_once: bool = False) -> str:
    """One look. What happened, in a line."""
    source, mac = PLACE / "source", Mac()
    commit, here = passed(), installed(mac.app)
    if here == commit:
        return f"{commit[:8]} is installed, and is the newest that passed"
    tries = last().get("tries", 0) if last().get("failed") == commit else 0
    if tries >= TRIES and not at_once:
        return f"{commit[:8]} didn't work here, so this waits for the next"
    try:
        run("git", "fetch", "--quiet", "--tags", "--force", "origin", "main", cwd=source)
        if not moves_on(source, here, commit):
            return f"{here[:8]} is installed, and {commit[:8]} brings nothing after it"
        new = build(source, commit)
        if why := waits(mac, at_once):
            return f"{commit[:8]} is built, and waits until {why}"
        try_out(new)
        if why := waits(mac, at_once):       # trying it took a while
            return f"{commit[:8]} is built, and waits until {why}"
        version = run(source / ".venv/bin/python", "-c", "from app.core.config import APP_VERSION; print(APP_VERSION)", cwd=source)
        major, minor, patch = (int(n) for n in version.split("."))
        swap(mac, new, PLACE / "before", commit[:8], next_version=f"{major}.{minor}.{patch + 1}")
    except (Stop, OSError, subprocess.TimeoutExpired) as exc:
        tries = TRIES if isinstance(exc, TakenBack) else tries + 1
        note(failed=commit, tries=tries, why=str(exc))
        if tries >= TRIES:
            subprocess.run(["osascript", "-e", 'display notification "The newest development version did not install. You still have the one before it." with title "Syntropy Health"'],
                           capture_output=True, stdin=subprocess.DEVNULL)
        raise Stop(str(exc)) from exc
    note(installed=commit, before=here)
    return f"installed {commit[:8]}, in place of {here[:8]}"


def follow() -> None:
    source = PLACE / "source"
    PLACE.mkdir(mode=0o700, exist_ok=True)
    if not source.exists():
        run("git", "clone", "--quiet", f"https://github.com/{REPOSITORY}.git", source)
    key = source / "app/core/release_key.py"
    if not key.exists():
        mine = Path(run("git", "rev-parse", "--path-format=absolute", "--git-common-dir", cwd=Path(__file__).parent)).parent / "app/core/release_key.py"
        if not mine.exists():
            raise Stop(f"{mine} isn't there: make it with scripts/release_key.py")
        key.symlink_to(mine)
    if not (source / "scripts/latest_here.py").exists():
        raise Stop("this isn't on main yet")
    run("uv", "sync", "--quiet", "--frozen", "--extra", "desktop", cwd=source)
    AGENT.parent.mkdir(exist_ok=True)
    with open(AGENT, "wb") as file:
        plistlib.dump({"Label": LABEL, "ProgramArguments": [str(source / ".venv/bin/python"), "-m", "scripts.latest_here", "look"],
                       "WorkingDirectory": str(source), "StartInterval": EVERY, "RunAtLoad": True, "ProcessType": "Background", "Nice": 10,
                       "EnvironmentVariables": {"PATH": f"{Path(shutil.which('uv') or '/opt/homebrew/bin/uv').parent}:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
                       "StandardOutPath": str(PLACE / "log.txt"), "StandardErrorPath": str(PLACE / "log.txt")}, file)
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
    run("launchctl", "bootstrap", f"gui/{os.getuid()}", AGENT)


def main(arguments: list[str]) -> int:
    what = arguments[0] if len(arguments) == 1 else ""
    try:
        if what == "follow":
            follow()
            say(f"following main; the log is {PLACE / 'log.txt'}")
        elif what == "stop":
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
            AGENT.unlink(missing_ok=True)
            say("stopped following main")
        elif what == "status":
            on = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"], capture_output=True).returncode == 0
            say(f"{'following main' if on else 'not following main'}; installed: {installed(APP)[:8]}; newest that passed: {passed()[:8]}; last: {last() or 'nothing yet'}")
        elif what in ("look", "now"):
            with open(PLACE / "lock", "w") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    say("another look is under way")
                    return 0
                say(look(at_once=what == "now"))
        else:
            print(__doc__)
            return 2
    except Stop as stop:
        say(f"stopped: {stop}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
