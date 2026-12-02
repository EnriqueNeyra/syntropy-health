"""Run by tests/test_desktop_start.py in its own process: the whole Mac app (window, menu bar item, its own server) with a
data folder of the test's making. Writes what the window showed as JSON."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "desktop")]
scenario, out = sys.argv[1], Path(sys.argv[2])
results: dict = {"pages": []}

import AppKit  # noqa: E402
import syntropy_desktop  # noqa: E402
from PyObjCTools import AppHelper  # noqa: E402

app = syntropy_desktop.DesktopApp(background=scenario == "damaged-at-login")

if scenario == "join":
    from app.services import network
    network.discover = lambda seconds=2.5: []       # the test's server is given by its address; nothing else is looked for

if scenario == "slow":
    from app import main as server_main
    start_up = server_main._start_up

    def slowly():
        time.sleep(8)
        start_up()

    server_main._start_up = slowly


def on_main(fn):
    done = threading.Event()
    box = {}

    def run():
        try:
            box["value"] = fn()
        finally:
            done.set()

    AppHelper.callAfter(run)
    done.wait(10)
    return box.get("value")


def page_text():
    box, done = {}, threading.Event()

    def finished(value, _error):
        box["text"] = value
        done.set()

    on_main(lambda: app.mac.webview.evaluateJavaScript_completionHandler_("document.body ? document.body.innerText : ''", finished))
    done.wait(5)
    return str(box.get("text") or "")


def picture(name):
    """Only when looking at it by hand (HARNESS_PICTURES names a folder)."""
    folder = os.environ.get("HARNESS_PICTURES")
    if not folder:
        return
    done = threading.Event()

    def taken(image, _error):
        rep = AppKit.NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
        rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, {}).writeToFile_atomically_(f"{folder}/{name}.png", True)
        done.set()

    on_main(lambda: app.mac.webview.takeSnapshotWithConfiguration_completionHandler_(None, taken))
    done.wait(5)


def click(label):
    """The page's own button, as a person would press it."""
    on_main(lambda: app.mac.webview.evaluateJavaScript_completionHandler_(
        f"[...document.querySelectorAll('button')].find(b => b.textContent.includes({json.dumps(label)})).click()", None))


def wait_for(check, seconds=40):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.2)
    return False


def snapshot():
    return {"url": on_main(lambda: str(app.mac.webview.URL().absoluteString()) if app.mac.webview.URL() else None),
            "away": app.mac.away, "visible": on_main(lambda: bool(app.mac.ns_window.isVisible())), "text": page_text()}


def answers():
    try:
        with urllib.request.urlopen(f"{app.server.check_url}/health", timeout=3) as r:
            return json.loads(r.read()).get("status")
    except OSError as exc:
        return getattr(exc, "code", "no answer")


def script():
    wait_for(lambda: app.mac and app.mac.webview is not None)
    if scenario == "slow":
        results["while_starting"] = None
        wait_for(lambda: "Starting" in page_text(), 10)
        time.sleep(5)       # a normal start never shows it: the window waits four seconds for the app's page
        results["while_starting"] = snapshot()
        picture("starting")
    wait_for(lambda: not app.starting, 60)
    wait_for(lambda: on_main(lambda: bool(app.mac.ns_window.isVisible())), 8)
    if scenario in ("normal", "slow"):
        # The window goes to the app's page once the server answers. A fixed second and a half wasn't always enough on a
        # shared Mac (2026-12-01: the window was still on its "Starting" page), so wait for it to have gone there.
        wait_for(lambda: str(on_main(lambda: app.mac.webview.URL().absoluteString() if app.mac.webview.URL() else "")
                             or "").startswith("http"), 30)
    time.sleep(1.5)
    results["first"] = snapshot()
    results["health"] = answers()
    picture(f"first-{scenario}")

    if scenario in ("damaged", "damaged-at-login"):
        results["buttons"] = page_buttons()
        # A person chooses a backup that's no good, then a good one.
        app.window.create_confirmation_dialog = lambda *_a, **_k: True
        app.message = lambda title, text: results.setdefault("messages", []).append([title, text])
        app.window.create_file_dialog = lambda *_a, **_k: (str(out.parent / "not-a-backup.db"),)
        click("Restore from a Backup")
        wait_for(lambda: results.get("messages"), 30)
        wait_for(lambda: not app.starting and "can't start" in page_text(), 40)
        results["after_bad_backup"] = snapshot()
        app.window.create_file_dialog = lambda *_a, **_k: (str(out.parent / "good-backup.db"),)
        click("Restore from a Backup")
        wait_for(lambda: answers() == "ok", 40)
        time.sleep(1.5)
        results["after_good_backup"] = snapshot()
        results["health_after"] = answers()
    elif scenario == "fresh":
        app.window.create_confirmation_dialog = lambda *_a, **_k: True
        click("Set It Aside")
        wait_for(lambda: answers() == "ok", 40)
        time.sleep(1.5)
        results["after_fresh"] = snapshot()
        results["health_after"] = answers()
    elif scenario == "normal":
        results["own_home"] = app.home_url
    elif scenario == "join":
        join()
    elif scenario == "quit":
        # Cmd-Q while the server takes a while to stop: the app stays responsive, then really ends.
        stop = app.server.stop

        def slow_stop():
            time.sleep(1.5)
            results["main_thread_free_while_stopping"] = on_main(lambda: True)
            out.write_text(json.dumps(results, default=str))
            return stop()

        app.server.stop = slow_stop
        AppHelper.callAfter(AppKit.NSApp.terminate_, None)
        time.sleep(30)      # the app ending ends this too; the test sees the time it took
        return

    out.write_text(json.dumps(results, default=str))
    time.sleep(0.5)
    os._exit(0)


def run_js(code):
    on_main(lambda: app.mac.webview.evaluateJavaScript_completionHandler_(code, None))


def join():
    """As a person would: Join your household, the server's address, then its code."""
    url, code = os.environ["HARNESS_JOIN_URL"], os.environ["HARNESS_JOIN_CODE"]
    own = app.server.url
    wait_for(lambda: "Join your household" in page_text(), 30)
    results["choice"] = page_text()
    click("Join your household")
    wait_for(lambda: "Or enter its address" in page_text(), 10)
    run_js(f"document.querySelector('#ob-url').value = {json.dumps(url)}; document.querySelector('#ob-address').requestSubmit();")
    wait_for(lambda: "Pair with" in page_text(), 20)
    results["code_page"] = page_text()
    picture("join-code")
    asked = results.setdefault("asked", [])
    # The app's own dialog, "Join … at …?": the person says yes.
    app.window.create_confirmation_dialog = lambda title, text: asked.append([title, text]) or True
    run_js("document.querySelector('#ob-code').value = 'AAAA-BBBB-CCCC'; document.querySelector('#ob-pair').requestSubmit();")
    wait_for(lambda: "isn't waiting" in page_text(), 20)
    picture("join-wrong-code")
    results["wrong_code"] = {"text": page_text(), "joined": app.joined}
    run_js(f"document.querySelector('#ob-code').value = {json.dumps(code)}; document.querySelector('#ob-pair').requestSubmit();")
    wait_for(lambda: (snapshot()["url"] or "").startswith(url) and "Welcome" in page_text(), 40)
    time.sleep(1)
    picture("joined")
    results["joined"] = {**snapshot(), "home": app.home_url, "joined": app.joined, "own_server": answers_at(own),
                         "token_kept": (app.pairing.token() or "").startswith("sh_screen_"), "pin": app.pairing.pin,
                         "prefs": json.loads((app.data / "desktop.json").read_text()),
                         "own_page_says": app.menu_state()}
    # The server's key changes (reinstalled, or another device at its address): opening it again says so.
    held = app.pairing.held()
    app.pairing.save(held["url"], held["name"], "a-different-key", held["server_id"], held["token"])
    app.open_joined()
    wait_for(lambda: "paired with" in page_text(), 20)
    time.sleep(1.2)
    picture("joined-key-changed")
    results["changed"] = {**snapshot(), "buttons": page_buttons()}


def answers_at(base):
    try:
        with urllib.request.urlopen(f"{base.replace('localhost', '127.0.0.1')}/health", timeout=3) as r:
            return json.loads(r.read()).get("status")
    except OSError as exc:
        return getattr(exc, "code", "no answer")


def page_buttons():
    box, done = {}, threading.Event()

    def finished(value, _error):
        box["value"] = value
        done.set()

    on_main(lambda: app.mac.webview.evaluateJavaScript_completionHandler_(
        "[...document.querySelectorAll('button')].map(b => b.textContent).join('|')", finished))
    done.wait(5)
    return str(box.get("value") or "").split("|")


threading.Thread(target=script, daemon=True).start()
app.run()
