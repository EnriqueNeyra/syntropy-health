"""Browser tests: the real app, a real server and the Chrome on this computer. Skipped where Playwright isn't installed
(``pip install -e ".[checks]"``) or there's no Chrome; CI runs them in its own job."""
from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterator

import httpx
import pytest

try:
    from playwright import sync_api
except ImportError:
    sync_api = None

collect_ignore_glob = ["test_*.py"] if sync_api is None else []

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "correct horse battery"
CSRF = {"X-Requested-With": "syntropy"}
WIDTHS = {"desktop": (1280, 860), "phone": (390, 800)}


# The server runs in its own process with its own data; these guard what runs in this one, where Playwright's loop would
# look like a request's.
@pytest.fixture(autouse=True)
def isolated_data() -> None:
    return None


@pytest.fixture(autouse=True)
def writes_stay_off_the_event_loop() -> None:
    return None


class Server:
    def __init__(self, data_dir: Path, env: dict[str, str] | None = None) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.log = (data_dir / "server.log").open("w")
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", str(ROOT), "--port", str(self.port), "--log-level", "warning"],
            cwd=ROOT, stdout=self.log, stderr=subprocess.STDOUT,
            env={**os.environ, "SYNTROPY_DATA_DIR": str(data_dir), "SYNTROPY_SCHEDULER": "false", "SYNTROPY_MDNS": "0",
                 "SYNTROPY_ALLOW_NO_PASSWORD": "1", **(env or {})})
        for _ in range(150):
            try:
                if httpx.get(f"{self.url}/api/status", timeout=1).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(0.1)
        self.stop()
        raise RuntimeError(f"The server didn't start: {(data_dir / 'server.log').read_text()[-2000:]}")

    def stop(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.log.close()

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=self.url, headers=CSRF, timeout=30)


def seed(server: Server, *, simulated: bool = True) -> httpx.Client:
    """A person with a little of everything, so the pages have something to draw."""
    c = server.client()
    r = c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True, "timezone": "America/New_York"})
    assert r.status_code == 200, r.text
    assert c.post("/api/onboarding/done").status_code == 200
    if simulated:
        assert c.put("/api/settings/developer", json={"enabled": True}).status_code == 200
        assert c.post("/api/connections/wearable", json={"provider": "oura", "mode": "simulated"}).status_code == 200
        for _ in range(150):
            if c.get("/api/biometrics/metrics").json().get("metrics"):
                break
            time.sleep(0.2)
        assert c.put("/api/settings/developer", json={"enabled": False}).status_code == 200
    r = c.post("/api/labs", json={"collected": "2026-01-15", "results": [{"test": "Glucose", "value": 92, "unit": "mg/dL", "ref_low": 70, "ref_high": 99}]})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    with sync_api.sync_playwright() as p:
        # E2E_ENGINE=firefox or webkit: the other engines people use this with, where they're installed.
        engine = os.environ.get("E2E_ENGINE")
        try:
            # On a Mac, Firefox's Tab goes only where the system's setting for keyboards says, which leaves out everything but fields.
            more = {"firefox_user_prefs": {"accessibility.tabfocus": 7}} if engine == "firefox" else {}
            chrome = getattr(p, engine).launch(headless=True, **more) if engine else p.chromium.launch(channel="chrome", headless=True)
        except sync_api.Error as exc:
            if engine:      # asked for by name, so skipping would pass with nothing tested
                raise
            pytest.skip(f"No Chrome here: {exc}")
        yield chrome
        chrome.close()


@pytest.fixture(scope="module")
def server(tmp_path_factory) -> Iterator[Server]:
    s = Server(tmp_path_factory.mktemp("e2e"))
    seed(s).close()
    yield s
    s.stop()


@pytest.fixture
def fresh_server(tmp_path) -> Iterator[Server]:
    s = Server(tmp_path)
    yield s
    s.stop()


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    """A server with the sample person, whose record is long enough to scroll."""
    server = Server(tmp_path_factory.mktemp("full"))
    with server.client() as c:
        c.post("/api/setup", json={"password": PASSWORD, "profile_name": "Alex", "accept_terms": True}).raise_for_status()
        c.post("/api/onboarding/done").raise_for_status()
        c.post("/api/profiles/sample").raise_for_status()
    yield server
    server.stop()


def left_behind(error: Any) -> bool:
    """Safari's engine calls a request the page left behind, by going elsewhere, an error of access control. The page's own
    server can't be the cause of one."""
    return re.search(r"/127\.0\.0\.1:\d+/\S* due to access control checks\.$", str(error)) is not None


# `appModule('ui.js')` in a page: one of the app's own scripts, the very copy that's running. Its address has a version in it.
APP_MODULE = "window.appModule = (name) => import(document.querySelector('script[type=module]').src.replace(/app\\.js$/, name));"


class Session:
    """A browser page that keeps what went wrong: uncaught errors, console errors, and anything but this server."""

    def __init__(self, browser: Any, server: Server, width: str = "desktop", dark: bool = False, sign_in: bool = True, **context: Any) -> None:
        w, h = WIDTHS[width]
        self.server = server
        self.errors: list[str] = []
        if os.environ.get("E2E_ENGINE") == "firefox":
            context.pop("is_mobile", None)       # it has no phones to pretend to be
        self.ctx = browser.new_context(viewport={"width": w, "height": h}, color_scheme="dark" if dark else "light",
                                       service_workers="block", **{"reduced_motion": "reduce", **context})
        # Safari's engine asks about the page's own pictures too (blob:), which are in the browser already.
        self.ctx.route(lambda url: not url.startswith((server.url, f"blob:{server.url}/")),
                       lambda route: (self.errors.append(f"left the server: {route.request.url}"), route.abort()))
        self.ctx.add_init_script(APP_MODULE)
        self.page = self.ctx.new_page()
        self.page.on("pageerror", lambda e: None if left_behind(e) else self.errors.append(f"page error: {e}"))
        # Firefox writes down that what draws in 3D tried whether it may make code of its own (it may not, and does without).
        self.page.on("console", lambda m: self.errors.append(f"console: {m.text}")
                     if m.type == "error" and not ("a JavaScript eval" in m.text and "/vendor/niivue/" in m.text) else None)
        self.page.set_default_timeout(10000)
        self.signed_in = sign_in
        if sign_in:
            r = self.ctx.request.post(f"{server.url}/api/auth/login", data={"password": PASSWORD}, headers=CSRF)
            assert r.ok, r.text()

    def open(self, hash_: str = "#/overview") -> Any:
        """Goes to an address and waits for its page. Within the app that's a hash change, as following a link is."""
        page = self.page
        if self.signed_in and page.locator("#view").count():
            if not page.url.endswith(hash_):
                page.evaluate("""(h) => new Promise((done) => {
                  window.addEventListener('hashchange', () => setTimeout(done), { once: true });
                  location.hash = h;
                })""", hash_)
        else:
            page.goto(f"{self.server.url}/{hash_}")
        if self.signed_in:
            page.wait_for_selector("#view:not([aria-busy])")
        self.settle()
        return page

    def settle(self) -> None:
        self.page.wait_for_load_state("networkidle")

    def close(self) -> None:
        self.ctx.close()


def add_record(page: Any, what: str) -> None:
    """Records has one button for everything that can be put in by hand, with a menu under it."""
    page.locator("#view [data-action=add]").click()
    page.get_by_role("menuitem", name=what, exact=True).click()


@pytest.fixture
def session(browser, server) -> Iterator[Session]:
    s = Session(browser, server)
    yield s
    s.close()
