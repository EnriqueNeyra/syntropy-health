"""
Test fixtures. Every test gets an isolated data directory (database + encryption key),
and nothing touches the network: EHR connections run against the in-process simulator.
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from typing import Any
from urllib.parse import parse_qs, urlparse

# What a developer has set must not change what the tests see, so this runs before anything imports the app: their
# .env isn't loaded (app.core.config), and settings exported in their shell are dropped.
os.environ["SYNTROPY_NO_DOTENV"] = "1"
for _var in [v for v in os.environ if v != "SYNTROPY_NO_DOTENV" and (v.startswith("SYNTROPY_") or v in ("PORT", "FORWARDED_ALLOW_IPS"))]:
    del os.environ[_var]

# The tests never touch a real Keychain or Windows' protected storage: test_keystore covers those with its own. The second is
# a seat belt, for a child process or a test that asks for the Keychain: it's a keychain that doesn't exist.
os.environ["SYNTROPY_KEY_STORE"] = "file"
os.environ["SYNTROPY_KEYCHAIN_FILE"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-such-keychain-db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from tests import pauses  # noqa: E402


def _open_any_database() -> None:
    """Many tests look inside the database with `import sqlite3`. That has to mean the same SQLite as the app, or its errors
    are other classes, and it has to open an encrypted file as the app would. A new file stays plain, so a test can still make
    a database as an earlier version would have."""
    import sqlite3 as standard

    from app.core.sqlite import HAS_ENCRYPTION, sqlite3
    if not HAS_ENCRYPTION:
        return
    from pathlib import Path

    real_connect = sqlite3.connect

    def unlocking_connect(target: Any, *args: Any, **kwargs: Any) -> Any:
        conn = real_connect(target, *args, **kwargs)
        name = str(target).removeprefix("file:").split("?")[0]
        if name != ":memory:":
            from app.core import db, security
            if db.is_encrypted(Path(name)):
                for key in security.known_database_keys():
                    probe = real_connect(name)
                    try:
                        db.use_key(probe, key)
                        probe.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
                        db.use_key(conn, key)
                        break
                    except sqlite3.DatabaseError:
                        pass
                    finally:
                        probe.close()
        return conn

    class Unlocking:
        """The module, with connect that knows the key. app.core.db has its own reference to the real one."""
        def __getattr__(self, name: str) -> Any:
            return getattr(sqlite3, name)
        connect = staticmethod(unlocking_connect)

    assert standard
    sys.modules["sqlite3"] = Unlocking()  # type: ignore[assignment]


_open_any_database()

BASE = "http://localhost:8000"
CSRF = {"X-Requested-With": "syntropy"}
PASSPHRASE = "correct horse battery"
LOCAL_CLIENT = ("127.0.0.1", 50000)      # setup is only accepted from nearby addresses
RELAY_KEY = "test-relay-key"


class BlockedNetwork(OSError):
    """A test tried to reach something other than this computer."""


_network_attempts: list[str] = []


def _is_this_computer(host: Any) -> bool:
    name = (host.decode() if isinstance(host, bytes) else str(host or "")).strip("[]").lower()
    return name in ("", "localhost", "::1", "::", "0.0.0.0") or name.startswith("127.") or name.endswith(".localhost")


def _network_guard(event: str, args: tuple) -> None:
    # An audit hook, so it also sees what C code and other libraries do. It raises, so the code under test behaves as
    # it would offline, and network_guard below fails the test even if that code catches the error.
    if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
        host = args[0]
    elif event in ("socket.connect", "socket.sendto") and isinstance(args[1], tuple):
        host = args[1][0]
    else:
        return
    if not _is_this_computer(host):
        _network_attempts.append(f"{event} {host}")
        raise BlockedNetwork(f"Tests don't use the network: {event} {host}")


sys.addaudithook(_network_guard)

pauses.start()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """A failure says so when the machine stopped during it, which nothing in the test's own output would show."""
    report = (yield).get_result()
    if report.failed:
        still = pauses.stood_still(time.monotonic() - call.duration)
        if still >= 0.1:        # less than that rounds to a pause of 0.0s, which says nothing
            report.sections.append(("This machine", f"Nothing in this process ran for {still:.1f}s of the "
                                                     f"{call.duration:.1f}s this took: the machine stood still."))


@pytest.fixture(autouse=True)
def network_guard():
    """Nothing but this computer: a test that reaches for anything else fails, so it stubs that call instead."""
    _network_attempts.clear()
    yield
    attempts, _network_attempts[:] = list(_network_attempts), []
    assert not attempts, f"This test tried to use the network: {attempts}"


@pytest.fixture
def only_an_address(monkeypatch):
    """For a test whose AI server is an address with nobody there: it's taken to have said that its models run on it. Every
    other test has the server really asked, wherever it is."""
    from app.services import ai_local

    async def runs_there(base_url, model, key=None):
        return None
    monkeypatch.setattr(ai_local, "passes_on_to", runs_there)


@pytest.fixture(autouse=True)
def writes_stay_off_the_event_loop(monkeypatch):
    """Waiting for the write lock on the event loop stops every request, so no test may reach db() from there."""
    from app.core import db
    on_the_loop: list[str] = []
    real = db._writer

    def writer(path):
        try:
            asyncio.get_running_loop()
            on_the_loop.append("".join(traceback.format_stack(limit=8)))
        except RuntimeError:
            pass
        conn = real(path)
        conn.execute("PRAGMA fullfsync = OFF")      # 5 ms per commit on a Mac, and these databases don't need to last
        return conn
    monkeypatch.setattr(db, "_writer", writer)
    yield
    assert not on_the_loop, f"A database write ran on the event loop:\n{on_the_loop[0]}"


# The server's work in the background, some of which carries on after its TestClient has closed. It finds the data folder
# in the environment each time, so left running it works in the next test's: on Mac CI it once made that test's database,
# with its key in a file, before the test had chosen the Keychain.
BACKGROUND = {"daily-rebuild", "data-fixes", "db-maintenance", "finish-deletes", "sample-count", "sample-recount",
              "directory-index", "import", "scans-3d", "scheduled-backup"}


def _background_finished(seconds: float = 30, but: str = "") -> None:
    """`but`: one to leave running, as the upkeep is for as long as the server."""
    deadline = time.monotonic() + seconds
    # Looked for again after each has finished: one can start another (a scan's import begins making what 3D needs).
    while running := [t for t in threading.enumerate() if t.name in BACKGROUND and t.name != but]:
        for thread in running:
            thread.join(max(0.0, deadline - time.monotonic()))
        if time.monotonic() >= deadline:
            return


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNTROPY_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SYNTROPY_DB_PATH", raising=False)
    monkeypatch.delenv("SYNTROPY_SECRET_KEY", raising=False)
    monkeypatch.setenv("SYNTROPY_SCHEDULER", "false")
    monkeypatch.setenv("SYNTROPY_MDNS", "0")
    # Many tests set up without a password (the development allowance); test_security covers requiring one.
    monkeypatch.setenv("SYNTROPY_ALLOW_NO_PASSWORD", "1")
    for var in ("SYNTROPY_LISTEN_HOST", "SYNTROPY_LISTEN_PORT", "SYNTROPY_NETWORK_PORT"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("TZ", "UTC")
    # Set, so a database that's already here is encrypted at start-up without waiting for its owner to choose
    # (test_database_encryption covers that choice).
    monkeypatch.setenv("SYNTROPY_DATABASE_ENCRYPTION", "1")
    # Vendor credentials from a developer's .env would change which client each test sees.
    for var in [v for v in os.environ if v.endswith(("_CLIENT_ID", "_CLIENT_SECRET"))]:
        monkeypatch.delenv(var, raising=False)
    # The tests run as a release build, with Syntropy's registrations (test_relay_key covers a build from the source).
    # A key written by scripts/release_key.py in this checkout is ignored.
    monkeypatch.setenv("SYNTROPY_RELAY_KEY", RELAY_KEY)
    monkeypatch.setitem(sys.modules, "app.core.release_key", None)
    from app.core import auth, db, security
    from app.store import sample_counts
    # A real password check takes a quarter of a second, on purpose. test_passwords covers the real settings.
    monkeypatch.setattr(security, "_SCRYPT_N", 2**10)
    db.reset_migration_cache()
    db._pace.clear()         # how fast this computer was at a kind of work, which another test may have made slow
    sample_counts.forget()   # counts are kept in memory; each test has its own database
    # Failed sign-ins are counted in memory too: another test's wrong passwords mustn't lock this one out.
    auth._failed_logins.clear()
    auth._all_failures.clear()
    from app.core import tries
    tries.reset_all()       # and wrong pairing codes
    yield tmp_path
    _background_finished()      # while the environment still names this test's folder
    db.reset_migration_cache()


@pytest.fixture
def plain_database(monkeypatch):
    """A server that doesn't encrypt its database: one from before encryption, one with it turned off, or an older backup.
    Name it before `client`, which is what starts the server."""
    monkeypatch.setenv("SYNTROPY_DATABASE_ENCRYPTION", "0")


# A server's first start makes its key, runs every migration and every one-time fix on an empty database: a fifth of a
# second, which over a few thousand tests was most of the suite's time. So the folder such a start leaves is made once,
# and a test that starts a server in an empty folder under the same settings gets a copy: a server that has started
# once before and nobody has set up. A test that sets anything else first, or puts a file there, starts from nothing as
# before, and so does one that asks for `first_start`.
_started_once: dict[str, Any] = {}


def _settings() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k.startswith("SYNTROPY_") and k != "SYNTROPY_DATA_DIR"}


def _start_and_stop() -> None:
    from app.core import data_fixes
    from app.main import create_app
    with TestClient(create_app(), base_url=BASE, client=LOCAL_CLIENT):
        if data_fixes._thread:
            data_fixes._thread.join(30)
    _background_finished()


def _forget_the_last_server() -> None:
    from app.core import db, security
    from app.store import sample_counts
    db.reset_migration_cache()
    security.forget_key()
    sample_counts.forget()


@pytest.fixture
def first_start():
    """This test's server starts in an empty folder: for a test about what a first start does. Name it before `client`."""
    _started_once["skip"] = True
    yield
    _started_once.pop("skip", None)


def _as_started_once(folder: Any, tmp_path_factory: Any, monkeypatch: Any) -> None:
    import shutil
    if _started_once.get("skip") or os.environ.get("SYNTROPY_DATA_DIR") != str(folder) or any(folder.iterdir()):
        return
    if "folder" not in _started_once:
        made = tmp_path_factory.mktemp("started-once")
        with monkeypatch.context() as during:
            during.setenv("SYNTROPY_DATA_DIR", str(made))
            _forget_the_last_server()
            _start_and_stop()
            _forget_the_last_server()
        _started_once.update(folder=made, settings=_settings())
    if _started_once["settings"] == _settings():
        shutil.copytree(_started_once["folder"], folder, dirs_exist_ok=True)


@pytest.fixture
def raw_client(tmp_path, tmp_path_factory, monkeypatch):
    from app.api import connections
    from app.core import data_fixes
    from app.main import create_app
    # A sync is answered when it's done, however slow the machine, and not with "running" while it carries on.
    monkeypatch.setattr(connections, "SYNC_NOW_WAIT", 600.0)
    _as_started_once(tmp_path, tmp_path_factory, monkeypatch)
    with TestClient(create_app(), base_url=BASE, client=LOCAL_CLIENT) as c:
        # Fixes run in the background at start-up. Left running, working out daily rollups again can remove a row a test has
        # just written.
        if data_fixes._thread:
            data_fixes._thread.join(30)
        yield c


@pytest.fixture
def client(raw_client):
    """A client that has completed setup (with a passphrase) and is logged in."""
    r = raw_client.post("/api/setup", json={"passphrase": PASSPHRASE, "profile_name": "Alex"}, headers=CSRF)
    assert r.status_code == 200, r.text
    raw_client.headers.update(CSRF)
    # Health systems connect for real by default; the tests drive the simulator, in developer mode.
    assert raw_client.put("/api/settings/developer", json={"enabled": True}).status_code == 200
    assert raw_client.put("/api/settings/platforms/epic", json={"mode": "simulated"}).status_code == 200
    return raw_client


def simulated_login(client: TestClient, auth_url: str, username: str = "alex.rivera", decision: str = "allow") -> str:
    """Drives the simulator's sign-in + consent pages like a browser; returns the callback URL."""
    parsed = urlparse(auth_url)
    params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    page = client.get(f"{parsed.path}?{parsed.query}")
    assert page.status_code == 200, page.text
    login = client.post("/sim/oauth/authorize", data={**params, "step": "login", "username": username, "password": "syntropy"})
    assert login.status_code == 200, login.text
    ticket = re.search(r"name='ticket' value='([^']+)'", login.text).group(1)
    consent = client.post("/sim/oauth/authorize", data={**params, "step": "consent", "ticket": ticket, "decision": decision},
                          follow_redirects=False)
    assert consent.status_code == 302
    return consent.headers["location"]


def connect_institution(client: TestClient, institution_id: str, username: str = "alex.rivera",
                        profile_id: str | None = None) -> dict[str, Any]:
    r = client.post("/api/connections/ehr", json={"institution_id": institution_id, "profile_id": profile_id})
    assert r.status_code == 200, r.text
    callback = simulated_login(client, r.json()["auth_url"], username)
    done = client.get(callback[len(BASE):], follow_redirects=False)
    assert done.status_code == 303, done.text
    location = done.headers["location"]
    assert "connected=" in location, location
    return {"connection_id": location.split("connected=")[1], "location": location}


@pytest.fixture
def keychain_file(tmp_path, monkeypatch):
    """A Mac keychain file of the test's own, never the login keychain."""
    from app.core import keystore
    if sys.platform != "darwin":
        pytest.skip("the Mac's Keychain")
    path = tmp_path.parent / f"{tmp_path.name}-test.keychain-db"
    for args in (["create-keychain", "-p", "test", str(path)], ["unlock-keychain", "-p", "test", str(path)],
                 ["set-keychain-settings", str(path)]):
        subprocess.run([keystore.SECURITY_TOOL, *args], check=True, capture_output=True)
    monkeypatch.setenv("SYNTROPY_KEYCHAIN_FILE", str(path))
    yield path
    subprocess.run([keystore.SECURITY_TOOL, "delete-keychain", str(path)], capture_output=True)
