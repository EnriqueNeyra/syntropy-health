"""Run by tests/test_desktop_pinning.py in its own process: the real MacWindow and pywebview around a real WKWebView, whose
home is a joined server's door (HTTPS with a certificate the test made, which nothing vouches for). Writes what happened
as JSON."""

from __future__ import annotations

import datetime
import http.server
import json
import os
import ssl
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "desktop")]
OUT = Path(sys.argv[1])
results: dict = {"trace": [], "refused": 0, "failures": []}
STARTED = time.monotonic()
WORK = Path(tempfile.mkdtemp(prefix="pin-harness-"))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

from app.core import tls  # noqa: E402


def trace(*what):
    results["trace"].append([round(time.monotonic() - STARTED, 2), *what])


def identity(name: str) -> tuple[Path, Path, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Syntropy Health")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(hours=1))
            .not_valid_after(now + datetime.timedelta(days=397))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("syntropyhealth.local")]), critical=False)
            .sign(key, hashes.SHA256()))
    cert_file, key_file = WORK / f"{name}.crt", WORK / f"{name}.key"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return cert_file, key_file, tls.pin_of(cert)


def site(name: str, ident, port: int = 0, https: bool = True) -> http.server.ThreadingHTTPServer:
    hits: list[str] = []

    class Pages(http.server.BaseHTTPRequestHandler):       # HTTP/1.0: a connection for each request
        def log_message(self, *_):
            pass

        def do_GET(self):  # noqa: N802
            hits.append(self.path)
            trace("served", name, self.path)
            if self.path == "/s.js":
                body, kind = b"window.__m.script = true;", "application/javascript"
            elif self.path == "/data.json":
                body, kind = json.dumps({"ok": True, "who": name}).encode(), "application/json"
            else:
                body, kind = (f"<!doctype html><title>{name}</title><body><h1>{name}</h1><script>window.__m = {{who: '{name}'}};"
                              "</script><script src='/s.js'></script><script>fetch('/data.json').then(r => r.json())"
                              ".then(j => { window.__m.fetch = j.ok; }).catch(e => { window.__m.fetch = 'err:' + e; });"
                              "</script></body>").encode(), "text/html"
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Pages)
    if https:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(ident[0], ident[1])
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
    server.hits = hits
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


RIGHT, WRONG = identity("right"), identity("wrong")
joined = site("joined", RIGHT)
other = site("other", WRONG)                         # another server nothing vouches for, not the joined one
portal = site("portal", None, https=False)           # a health system's sign-in page, say
PORT = joined.server_address[1]
HOME = f"https://127.0.0.1:{PORT}"
OTHER = f"https://127.0.0.1:{other.server_address[1]}"
PORTAL = f"http://127.0.0.1:{portal.server_address[1]}"

import webbrowser  # noqa: E402

import webview  # noqa: E402
from PyObjCTools import AppHelper  # noqa: E402

webbrowser.open = lambda url, *a, **k: True
import mac_window  # noqa: E402
import sites  # noqa: E402
from mac_window import MacWindow  # noqa: E402


class Prefs:
    def get(self, _key, default=None):
        return default

    def number(self, _key, default, _low, _high):
        return default

    def set(self, _key, _value):
        pass


def refused():
    results["refused"] += 1
    trace("refused")


sites.guard_external_links()
window = webview.create_window("Syntropy Health", html="<p>starting</p>", width=900, height=600, hidden=True)
location = sites.Location(lambda: HOME)
mac = MacWindow(window, background=True, prefs=Prefs(),
                tray_actions={k: (lambda: None) for k in ("browser", "lan", "switch", "updates")},
                dock_menu_state=lambda: {"joined": "Mac mini"}, on_request=lambda m: None, home_url=lambda: HOME,
                location=location, on_load_failed=lambda *a: results["failures"].append([str(x) for x in a]),
                pinned=lambda: sites.PinnedServer(HOME, RIGHT[2], refused))


def on_main(fn):
    done, box = threading.Event(), {}

    def run():
        try:
            box["value"] = fn()
        finally:
            done.set()

    AppHelper.callAfter(run)
    done.wait(10)
    return box.get("value")


def until(check, seconds=10.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.1)
    return False


def evaluate(view, code):
    box, done = {}, threading.Event()

    def finished(value, _error):
        box["value"] = value
        done.set()

    AppHelper.callAfter(lambda: view().evaluateJavaScript_completionHandler_(code, finished))
    done.wait(5)
    return box.get("value")


def page():
    try:
        return json.loads(evaluate(lambda: mac.webview, "JSON.stringify({m: window.__m || null, href: location.href})") or "{}")
    except ValueError:
        return {}


def sheet_page():
    try:
        return json.loads(evaluate(lambda: mac.sheet.webview, "JSON.stringify({m: window.__m || null, href: location.href})") or "{}")
    except (ValueError, AttributeError):
        return {}


def loaded(seen, who):
    m = seen.get("m") or {}
    return m.get("who") == who and m.get("script") is True and m.get("fetch") is True


def visit(url):
    before = len(results["failures"])
    window.load_url(url)
    until(lambda: loaded(page(), "joined") or len(results["failures"]) > before or results["refused"], 8)
    time.sleep(0.8)
    return page()


def set_cookie(url, name, value):
    from Foundation import NSHTTPCookie, NSURL
    done = threading.Event()
    host = url.split("//")[1].split(":")[0]
    secure = url.startswith("https")
    cookie = NSHTTPCookie.cookieWithProperties_({"Name": name, "Value": value, "Domain": host, "Path": "/",
                                                  "Secure": "TRUE" if secure else "FALSE",
                                                  "OriginURL": NSURL.URLWithString_(url)})
    on_main(lambda: mac.webview.configuration().websiteDataStore().httpCookieStore().setCookie_completionHandler_(cookie, done.set))
    done.wait(5)


def cookies():
    box, done = {}, threading.Event()

    def got(found):
        box["value"] = sorted(f"{c.domain()}:{c.name()}" for c in (found or []))
        done.set()

    on_main(lambda: mac.webview.configuration().websiteDataStore().httpCookieStore().getAllCookies_(got))
    done.wait(5)
    return box.get("value")


def scenario():
    until(lambda: mac.webview is not None)
    try:
        # The joined server, by its pinned key: the page, its script and its fetch.
        results["pinned"] = visit(f"{HOME}/")
        results["pinned_ok"] = loaded(results["pinned"], "joined")
        results["refused_so_far"] = results["refused"]

        # Another server nothing vouches for: the system's own answer, which refuses it. Not the pin's business.
        visit(f"{OTHER}/")
        results["other_served"] = list(other.hits)
        results["other_page"] = page()
        results["refused_after_other"] = results["refused"]

        # The sign-in sheet takes a sign-in back to the joined server's callback, by the same pin.
        on_main(mac.show)
        window.load_url(f"{HOME}/page")
        until(lambda: (page().get("href") or "").endswith("/page") and not mac.away)
        evaluate(lambda: mac.webview, f"location.assign({json.dumps(PORTAL + '/portal')}); true")
        until(lambda: mac.sheet is not None and (sheet_page().get("href") or "").startswith(PORTAL))
        evaluate(lambda: mac.sheet.webview, f"location.href={json.dumps(HOME + '/callback/choose')}; true")
        until(lambda: loaded(sheet_page(), "joined"))
        results["sheet_pinned"] = sheet_page()
        results["sheet_pinned_ok"] = loaded(results["sheet_pinned"], "joined")

        # The joined server goes, and another key answers at its very address.
        joined.shutdown()
        joined.server_close()
        time.sleep(0.5)
        impostor = site("impostor", WRONG, PORT)
        results["refused_before_swap"] = results["refused"]
        evaluate(lambda: mac.sheet.webview, f"location.href={json.dumps(HOME + '/callback/choose?again=1')}; true")
        until(lambda: results["refused"] > results["refused_before_swap"], 8)
        time.sleep(0.8)
        results["sheet_after_swap"] = sheet_page()
        results["refused_in_sheet"] = results["refused"] - results["refused_before_swap"]
        on_main(lambda: mac.sheet.cancel())
        until(lambda: mac.sheet is None)

        before = results["refused"]
        results["swapped"] = visit(f"{HOME}/")
        results["refused_in_window"] = results["refused"] - before
        results["impostor_served"] = list(impostor.hits)

        # Leaving the joined server: what the window kept for it goes, and nobody else's.
        # (Cookies belong to a host, not a port: the other site here is this computer by another name.)
        set_cookie(HOME, "__Host-syntropy_screen", "door")
        set_cookie(PORTAL.replace("127.0.0.1", "localhost"), "elsewhere", "kept")
        time.sleep(0.5)
        results["cookies_before"] = cookies()
        mac.forget_site_data(HOME)
        results["cookies_after"] = cookies()
    except Exception as exc:  # noqa: BLE001
        results["error"] = repr(exc)
    finally:
        OUT.write_text(json.dumps(results, default=str))
        AppHelper.callAfter(mac.quit_app)


def started():
    mac.install()
    threading.Thread(target=scenario, daemon=True).start()


os.environ.setdefault("PYWEBVIEW_LOG", "ERROR")
assert mac_window._PageDelegate is not None
webview.start(started, private_mode=True)
