"""Scans' "A folder or a disc" in the Windows app: the script its window runs in the page (desktop/windows_window.py), in a real
Chromium, with the window's own way of handing over the folder. Its dialog only exists on Windows."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import dicom_phantom as phantom
from tests.e2e.conftest import Session, seed

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop"))
import sites  # noqa: E402
import windows_window  # noqa: E402

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36 SyntropyHealthDesktop/9.9.9 ({})"
SAID = "window.said = []; window.chrome = { webview: { postMessage: (m) => window.said.push(JSON.parse(m)) } };"


@pytest.fixture
def choose(browser, fresh_server):
    """Opens Scans in the shell given and presses "A folder or a disc". Says whether the browser's own dialog came."""
    seed(fresh_server, simulated=False).close()
    sessions = []

    def go(shell: str) -> tuple[Session, list]:
        s = Session(browser, fresh_server, user_agent=UA.format(shell))
        sessions.append(s)
        s.page.add_init_script(SAID)
        s.page.add_init_script(windows_window.ASK_FOR_FOLDER)
        choosers: list = []
        s.page.on("filechooser", choosers.append)
        s.open("#/scans")
        s.page.get_by_role("button", name="Add scans").first.click()
        s.page.get_by_role("menuitem", name="A folder or a disc").click()
        s.page.wait_for_timeout(500)
        return s, choosers
    yield go
    for s in sessions:
        s.close()


def test_the_window_asks_and_the_page_brings_in_the_folder(browser, choose, fresh_server, tmp_path, monkeypatch):
    if browser.browser_type.name != "chromium":
        pytest.skip("The Windows app's window is Chrome's engine, and hands the folder over through it")
    disc = tmp_path / "disc" / "DICOM"
    disc.mkdir(parents=True)
    for k, data in enumerate(phantom.chest_xray()[1]):
        (disc / f"IM{k:06d}").write_bytes(data)
    s, choosers = choose("Windows")
    assert choosers == [] and {"type": "choose-folder"} in s.page.evaluate("window.said")

    cdp = s.ctx.new_cdp_session(s.page)
    monkeypatch.setattr(windows_window, "devtools", lambda _core, method, params, done: done(json.dumps(cdp.send(method, json.loads(params)))))
    window = windows_window.WindowsWindow(SimpleNamespace(uid="x"), sites.Location(lambda: fresh_server.url), lambda: fresh_server.url,
                                          lambda m: None, lambda: None)
    window.keys, window.on_ui, window.ask_folder = SimpleNamespace(core=None), lambda fn: fn(), lambda: str(tmp_path / "disc")
    window.page_said(s.page.url, {"type": "choose-folder"})
    s.page.locator(".scan-tile", has_text="Chest X-ray").wait_for()
    assert s.errors == []


def test_a_mac_keeps_its_own_way(browser, choose):
    if browser.browser_type.name == "firefox":
        pytest.skip("Neither app's window is Firefox, and the test tool doesn't see its dialog for a folder")
    s, choosers = choose("Mac")
    assert len(choosers) == 1 and {"type": "choose-folder"} not in s.page.evaluate("window.said")
