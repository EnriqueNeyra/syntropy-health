"""Keeps the app on the maintainer's own Mac at what's on main, to try it before it's released.

    python -m scripts.latest_here follow      start doing that: looks every ten minutes, from login on
    python -m scripts.latest_here stop        stop; the app stays as it is and gets releases again
    python -m scripts.latest_here now         look once, and install without waiting for a quiet moment
    python -m scripts.latest_here status      what's installed, what's on main, and how the last try went

Releases go out once a week (scripts/release.py). This builds main's newest commit that passed CI, in a checkout of its own, signed
with the maintainer's own certificate, so the app keeps its Keychain item and its place in the firewall. It then takes the
installed app's place, as the app's own updater does it (desktop/updater.py): once the window is closed, or nobody has touched the
Mac for half an hour. The database is copied first. If the new app doesn't come up, the one before it is put back, and it puts
its database back if the new one had upgraded it. A look that's cut off half way (a logout, a full disk) is finished or undone by the
next one, from what `swap-forward`, `swap-back` or `swap-done` says was going on: moving those needs no room.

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
from typing import Any, Callable, Optional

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
COPIES = 2                 # of the database, from before the last installs
KEPT = 3 * 86400           # seconds they stay: what's deleted in the app is still in them


class Stop(Exception):
    """Nothing was changed, and why."""


class Wait(Exception):
    """Not now, and what it waits for."""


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
    def before(one: str, other: str) -> bool:
        return subprocess.run(["git", "merge-base", "--is-ancestor", one, other], cwd=source, capture_output=True).returncode == 0
    return before(old, new) and before(new, "origin/main")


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
        try:
            run("desktop/build-mac.sh", cwd=source, env={"PYTHON": str(source / ".venv/bin/python"), "SIGN_ID": identity, "SYNTROPY_COMMIT": commit})
            if installed(app) != commit:
                raise Stop("the build doesn't say which commit it's from")
        except BaseException:
            shutil.rmtree(app, ignore_errors=True)       # half of one would be taken for the whole next time
            raise
    try:
        run("codesign", "--verify", "--deep", "--strict", f"-R={SIGNED.format(team=team)}", app)
    except Stop:
        shutil.rmtree(app, ignore_errors=True)
        raise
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

    def __init__(self, app: Path = APP, data: Path = DATA, opening: tuple[str, ...] = ()):
        self.app, self.data, self.opening = app, data, opening
        self.exe = str(app / "Contents/MacOS/Syntropy Health")

    def pids(self) -> list[int]:
        """The app itself: the same program also serves AI apps and the command line, and those have more in their command."""
        lines = run("ps", "-axo", "pid=,command=").splitlines()
        return [int(pid) for pid, _, command in (line.strip().partition(" ") for line in lines) if command.strip() in (self.exe, f"{self.exe} --background")]

    def window_open(self) -> bool:
        """The app is in the Dock while its window is open, and only in the menu bar once that's closed."""
        # Asked from a new process each time: AppKit goes on giving its first answer to a program that has no run loop.
        ask = ("import sys, AppKit\nfor pid in sys.argv[1:]:\n    app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(int(pid))\n"
               "    print(app.activationPolicy() if app else -1)")
        return "0" in run(sys.executable, "-c", ask, *(str(pid) for pid in self.pids())).split()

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
        for signal, seconds in ((15, 20), (9, 5)):
            for pid in self.pids():
                try:
                    os.kill(pid, signal)
                except ProcessLookupError:
                    pass
            for _ in range(seconds * 2):
                if not self.pids():
                    return
                time.sleep(0.5)

    def open(self, window: bool) -> None:
        run("open", *self.opening, self.app) if window else run("open", "-g", *self.opening, self.app, "--args", "--background")


def keep_copy(data: Path, copies: Path, name: str) -> None:
    """The database as it is now. A clone: it's made at once and takes no room until the two differ."""
    folder = copies / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    folder.mkdir(parents=True, mode=0o700)
    files = [data / "syntropy.db", data / "syntropy.db-wal"]

    def looks() -> list:
        return [(f.stat().st_size, f.stat().st_mtime_ns) if f.exists() else None for f in files]
    for _ in range(5):
        before = looks()
        for file in files:
            (folder / file.name).unlink(missing_ok=True)
            if file.exists():
                run("cp", "-c", "-p", file, folder / file.name)
        if looks() == before:        # an AI app's server can write between the two, and they only make sense together
            break
        time.sleep(1)
    else:
        raise Stop("the database was being written to all the time, so it couldn't be copied")
    drop_copies(copies)


def drop_copies(copies: Path, now: Optional[float] = None) -> None:
    kept = sorted(p for p in copies.iterdir() if p.is_dir()) if copies.is_dir() else []
    for n, old in enumerate(reversed(kept)):
        if n >= COPIES or (now or time.time()) - old.stat().st_mtime > KEPT:
            shutil.rmtree(old, ignore_errors=True)


def beside(app: Path) -> tuple[Path, Path]:
    """Where the new app waits, and where the old one does. Not the updater's names: each app clears those away as it starts."""
    return app.with_name(f".{app.name}.next"), app.with_name(f".{app.name}.before")


def swap(mac: Mac, new: Path, place: Path, commit: str, *, version: str, still: Callable[[], str] = lambda: "", **watch: Any) -> None:
    """Puts `new` where the app is, and the old one back if it doesn't come up. `version` is the new one's."""
    staged, old = beside(mac.app)
    updates, forward = mac.data / "updates", place / "swap-forward"
    attempt = updates / "update-attempt.json"
    updates.mkdir(exist_ok=True)

    def its_own() -> str:
        return "the app's own update is done" if attempt.exists() and time.time() - attempt.stat().st_mtime < 2 * STARTING else ""
    if why := its_own():
        raise Wait(why)
    for left in (staged, old):
        clear(left)
    run("ditto", new, staged)
    if why := still() or its_own():    # copying it took a while
        clear(staged)
        raise Wait(why)
    # Everything that going back needs is written now, while there's room. In the updater's words, so the app that's back also puts
    # its database back if the new one had upgraded it (updater.review_last_attempt). It has to be told of a version after its own.
    began = time.time()
    after = ".".join([*version.split(".")[:2], str(int(version.split(".")[2]) + 1)])
    ready = place / "swap-ready"
    clear(ready)
    ready.mkdir(parents=True)
    put(ready / "state.json", json.dumps({"commit": commit, "window": mac.window_open()}))
    put(ready / "update-attempt.json", json.dumps({"version": after, "from": "main", "at": began}))
    put(ready / "update-result.json", json.dumps({"outcome": "rolled-back", "detail": "The newest version from main didn't start here."}))
    for mark in ("update-ok", "update-bad"):
        (updates / mark).unlink(missing_ok=True)
    put(attempt, json.dumps({"version": version, "from": "main", "at": began}))      # so the new app says how its start went
    ready.rename(forward)
    try:
        mac.quit()
        keep_copy(mac.data, place / "before", commit[:8])
        mac.app.rename(old)
        staged.rename(mac.app)
    except (Stop, OSError):
        settle(mac, place, **watch)
        raise
    settle(mac, place, **watch)


def clear(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def put(path: Path, text: str) -> None:
    """Really on the disk, so a power cut can't leave it empty."""
    with open(path, "w") as file:
        file.write(text)
        file.flush()
        fcntl.fcntl(file, fcntl.F_FULLFSYNC)


def told(folder: Path) -> dict:
    """Which commit a swap is for and whether the window was open. Putting things right matters more than knowing either."""
    try:
        state = json.loads((folder / "state.json").read_text())
        return {"commit": str(state["commit"]), "window": bool(state["window"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"commit": "", "window": False}


def started(mac: Mac) -> bool:
    """The new app said that it started: it puts this file away then (updater.started_fine). From there on it's never taken back, since
    what's been saved with it would be put aside too."""
    return not (mac.data / "updates/update-attempt.json").exists()


def settle(mac: Mac, place: Path, **watch: Any) -> None:
    """Finishes the swap that's under way, if any, or undoes it: right after the apps changed places, or at the next look when the last
    one was cut off. Every step can be done again."""
    staged, old = beside(mac.app)
    forward, back, done = (place / f"swap-{what}" for what in ("forward", "back", "done"))
    updates, why = mac.data / "updates", "it was cut off while going back"
    if forward.exists():
        window = told(forward)["window"]
        if not old.exists() or not mac.app.exists():       # the new one never ran
            if not mac.app.exists():
                old.rename(mac.app)
            (updates / "update-attempt.json").unlink(missing_ok=True)
            if not mac.pids():
                mac.open(window)
            forward.rename(done)
        else:
            try:
                if not mac.pids() and not started(mac):
                    mac.open(window)
                why = came_up(mac, **watch)
            except (Stop, OSError) as exc:
                why = str(exc)
            forward.rename(back if why else done)
    if back.exists():
        state = told(back)
        if old.exists() or (back / "update-attempt.json").exists():      # the old one may have been opened too early to put its database back
            mac.end()
        if old.exists():
            if mac.app.exists():
                mac.app.rename(mac.app.with_name(f".{mac.app.name}.bad-{time.time_ns()}"))
            old.rename(mac.app)
        for name in ("update-result.json", "update-attempt.json"):
            if (back / name).exists():
                (back / name).replace(updates / name)
        if not mac.pids():
            mac.open(state["window"])
        back.rename(done)
        settle(mac, place)
        raise TakenBack(f"{state['commit'][:8] or 'the new version'} was taken back: {why}")
    if done.exists():
        for left in (staged, old, *mac.app.parent.glob(f".{mac.app.name}.bad-*")):
            clear(left)
        (updates / "update-ok").unlink(missing_ok=True)
        clear(done)


def came_up(mac: Mac, starting: float = STARTING, tick: float = 2, clock: Callable[[], float] = time.monotonic) -> str:
    """Nothing once it answers and goes on doing so, or what went wrong. The clock stands still while the Mac sleeps."""
    until, gone, well, bad = clock() + starting, 0.0, 0, mac.data / "updates/update-bad"
    while True:
        late = clock() >= until
        if started(mac):
            return ""
        if bad.exists():
            return bad.read_text(errors="replace")[:300]
        well = well + 1 if mac.works() else 0
        if well >= 3:
            return ""
        gone = 0 if mac.pids() else gone + (tick or 1)
        if gone >= GONE:
            return "it closed as soon as it opened"
        if late and not well:
            return "it took too long to start"
        time.sleep(tick)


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
    source, mac, commit = PLACE / "source", Mac(), ""
    drop_copies(PLACE / "before")
    # Gone when this is. Without it the Mac can fall asleep half way.
    subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL)
    try:
        commit = told(PLACE / "swap-forward")["commit"] or told(PLACE / "swap-back")["commit"]
        settle(mac, PLACE)
        commit, here = passed(), installed(mac.app)
        if here == commit:
            return f"{commit[:8]} is installed, and is the newest that passed"
        if tries(commit) >= TRIES and not at_once:
            return f"{commit[:8]} didn't work here, so this waits for the next"
        run("git", "fetch", "--quiet", "--tags", "--force", "origin", "main", cwd=source)
        if not moves_on(source, here, commit):
            return f"{here[:8]} is installed, and {commit[:8]} brings nothing after it"
        new = build(source, commit)
        if why := waits(mac, at_once):
            raise Wait(why)
        try_out(new)
        version = run(source / ".venv/bin/python", "-c", "from app.core.config import APP_VERSION; print(APP_VERSION)", cwd=source)
        swap(mac, new, PLACE, commit, version=version, still=lambda: waits(mac, at_once))
    except Wait as wait:
        return f"{commit[:8]} is built, and waits until {wait}"
    except (Stop, OSError, subprocess.TimeoutExpired) as exc:
        if commit:
            so_far = TRIES if isinstance(exc, TakenBack) else tries(commit) + 1
            note(failed=commit, tries=so_far, why=str(exc))
            if so_far == TRIES:
                subprocess.run(["osascript", "-e", 'display notification "The newest development version did not install. You still have the one before it." with title "Syntropy Health"'],
                               capture_output=True, stdin=subprocess.DEVNULL)
        raise Stop(str(exc)) from exc
    note(installed=commit, before=here)
    return f"installed {commit[:8]}, in place of {here[:8]}"


def tries(commit: str) -> int:
    return last().get("tries", 0) if last().get("failed") == commit else 0


def follow() -> None:
    source = PLACE / "source"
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
    if what not in ("follow", "stop", "status", "look", "now"):
        print(__doc__)
        return 2
    try:
        if what == "status":
            on = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"], capture_output=True).returncode == 0
            say(f"{'following main' if on else 'not following main'}; installed: {installed(APP)[:8]}; newest that passed: {passed()[:8]}; last: {last() or 'nothing yet'}")
            return 0
        PLACE.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(PLACE / "lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if what == "look":
                    return 0
                say("waiting for the look that's under way")       # stopping it could leave the app closed until the next one
                fcntl.flock(lock, fcntl.LOCK_EX)
            if what == "follow":
                follow()
                say(f"following main; the log is {PLACE / 'log.txt'}")
            elif what == "stop":
                subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
                AGENT.unlink(missing_ok=True)
                clear(PLACE / "before")
                say("stopped following main")
            else:
                say(look(at_once=what == "now"))
    except Stop as stop:
        say(f"stopped: {stop}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
