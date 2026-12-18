"""Run in CI on Windows (the windows job in .github/workflows/apps.yml), from source: a real WebView2 window, guarded by the
app's own desktop/windows_window.guard_edge, opening servers that hold certificates made here. Each question at an address
of its own, since WebView2 remembers what it decided about an address for the rest of the session:

- a server nothing vouches for, with no server joined: refused, and never asked for a page;
- the joined server, by its pinned key: its page, script and fetch all load;
- the same key under another host name, pinned there: loads;
- a wrong key at the joined server's address: refused, never asked for a page, and the app told;
- a different key at an address whose key was accepted before: never asked for a page;
- with --trust-test-root (CI only: it adds a root certificate to this machine's store, and takes it out again): a
  certificate Windows trusts, with another key, at the joined server's address. WebView2 asks nothing about it, so the
  page loads; the app's check afterwards must leave it and tell the app. Whether the first request was answered is
  recorded, as the limit it is (see windows_window's docstring).

Writes what happened as JSON to the path given, and exits non-zero unless every check held."""

from __future__ import annotations

import datetime
import http.server
import ipaddress
import json
import os
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "desktop")]

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID  # noqa: E402

from app.core import tls  # noqa: E402

WORK = Path(tempfile.mkdtemp(prefix="pin-check-"))
OUT = Path(sys.argv[1])
TRUST_ROOT = "--trust-test-root" in sys.argv
results: dict = {"checks": {}, "refused": [], "trace": []}
STARTED = time.monotonic()


def trace(*what):
    results["trace"].append([round(time.monotonic() - STARTED, 2), *what])


def _write(name: str, key, cert) -> tuple[Path, Path]:
    cert_file, key_file = WORK / f"{name}.crt", WORK / f"{name}.key"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return cert_file, key_file


def self_made(name: str, key=None) -> tuple[Path, Path, str]:
    """As a server's own certificate is (app.core.tls): nothing vouches for it."""
    key = key or ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Syntropy Health")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(hours=1))
            .not_valid_after(now + datetime.timedelta(days=397))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("syntropyhealth.local")]), critical=False)
            .sign(key, hashes.SHA256()))
    return (*_write(name, key, cert), tls.pin_of(cert))


def trusted(name: str) -> tuple[Path, Path, str, Path]:
    """A certificate for 127.0.0.1 from a root this script makes (and CI adds to the machine's store)."""
    now = datetime.datetime.now(datetime.timezone.utc)
    root_key = ec.generate_private_key(ec.SECP256R1())
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Syntropy Health pin check (temporary)")])
    root = (x509.CertificateBuilder().subject_name(root_name).issuer_name(root_name).public_key(root_key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(hours=1))
            .not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
                                         encipher_only=False, decipher_only=False), critical=True)
            .sign(root_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")]))
            .issuer_name(root_name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(hours=1)).not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(root_key, hashes.SHA256()))
    root_file = WORK / "root.cer"
    root_file.write_bytes(root.public_bytes(serialization.Encoding.DER))
    return (*_write(name, key, leaf), tls.pin_of(leaf), root_file)


def site(name: str, ident, port: int = 0) -> http.server.ThreadingHTTPServer:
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
                body, kind = (f"<html><body><h1>{name}</h1><script>window.__m = {{who: '{name}'}};</script>"
                              "<script src='/s.js'></script><script>fetch('/data.json').then(r => r.json())"
                              ".then(j => { window.__m.fetch = j.ok; }).catch(e => { window.__m.fetch = 'err:' + e; });"
                              "</script></body></html>").encode(), "text/html"
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Pages)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(ident[0], ident[1])
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    server.hits = hits
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


import webview  # noqa: E402
import webview.platforms.winforms  # noqa: E402,F401 - loads what EdgeChrome needs, in pywebview's own order
from webview.platforms import edgechromium  # noqa: E402

import sites  # noqa: E402
import windows_window  # noqa: E402

JOINED: dict = {"site": None}
WINDOW: dict = {}


def refused() -> None:
    """What the app does on hearing it (DesktopApp.server_key_refused): leave for a page of its own."""
    results["refused"].append(round(time.monotonic() - STARTED, 2))
    trace("refused")
    if WINDOW.get("w"):
        threading.Thread(target=WINDOW["w"].load_url, args=("about:blank",), daemon=True).start()


def join(url: str, pin: str) -> None:
    JOINED["site"] = sites.PinnedServer(url, pin, refused)


def state(window) -> dict:
    try:
        return json.loads(window.evaluate_js("JSON.stringify({m: window.__m || null, href: location.href})") or "{}")
    except Exception as exc:  # noqa: BLE001
        return {"error": repr(exc)}


def visit(window, url: str, server, want) -> dict:
    """Load url and report what the page became, what the server was asked, and whether the app was told. ``want`` is
    the site name expected to load, or None for a refusal, which is given the whole wait to prove nothing arrives."""
    del server.hits[:]
    told = len(results["refused"])
    window.load_url(url)
    deadline, seen = time.monotonic() + (10.0 if want else 6.0), {}
    while time.monotonic() < deadline:
        time.sleep(0.25)
        seen = state(window)
        m = seen.get("m") or {}
        if want and m.get("who") == want and m.get("script") and m.get("fetch") is True:
            break
    seen["served"] = list(server.hits)
    seen["told"] = len(results["refused"]) - told
    return seen


def loaded(seen: dict, name: str) -> bool:
    m = seen.get("m") or {}
    return m.get("who") == name and m.get("script") is True and m.get("fetch") is True


def run(window) -> None:
    WINDOW["w"] = window
    root = None
    try:
        c = results["checks"]
        results["keys_available"] = KEYS.ready.wait(60) and KEYS.available      # 20 s wasn't always enough on a slow runner
        c["this WebView2 can hold a server to its key"] = results["keys_available"]
        right_key = ec.generate_private_key(ec.SECP256R1())
        right, other_name, wrong, unpinned = self_made("right", right_key), self_made("same-key", right_key), self_made("wrong"), self_made("unpinned")

        u = site("unpinned", unpinned)
        seen = visit(window, f"https://127.0.0.1:{u.server_address[1]}/", u, None)
        c["unpinned server is refused"] = not seen["served"] and not loaded(seen, "unpinned")
        results["unpinned"] = seen

        a = site("right", right)
        pa = a.server_address[1]
        join(f"https://127.0.0.1:{pa}", right[2])
        seen = visit(window, f"https://127.0.0.1:{pa}/", a, "right")
        c["pinned key loads page, script and fetch"] = loaded(seen, "right") and seen["told"] == 0
        results["pinned"] = seen

        b = site("same-key", other_name)
        join(f"https://localhost:{b.server_address[1]}", right[2])
        seen = visit(window, f"https://localhost:{b.server_address[1]}/", b, "same-key")
        c["same key under another host name loads"] = loaded(seen, "same-key")
        results["other name"] = seen

        w = site("wrong", wrong)
        join(f"https://127.0.0.1:{w.server_address[1]}", right[2])
        seen = visit(window, f"https://127.0.0.1:{w.server_address[1]}/", w, None)
        c["a wrong key is refused, unasked, and the app told"] = not seen["served"] and seen["told"] >= 1
        results["wrong key"] = seen

        # The nasty one: WebView2 remembers "always allow" for the session. Another key where one was allowed.
        a.shutdown()
        a.server_close()
        time.sleep(0.5)
        swapped = site("swapped", wrong, pa)
        join(f"https://127.0.0.1:{pa}", right[2])
        seen = visit(window, f"https://127.0.0.1:{pa}/", swapped, None)
        c["a different key at an accepted address gets no request"] = not seen["served"] and not loaded(seen, "swapped")
        results["swapped"] = seen
        swapped.shutdown()
        swapped.server_close()

        if TRUST_ROOT:
            impostor_ident = trusted("trusted")
            root = impostor_ident[3]
            added = subprocess.run(["certutil", "-addstore", "-f", "Root", str(root)], capture_output=True, text=True)
            results["root_added"] = added.returncode == 0
            t = site("trusted", impostor_ident)
            join(f"https://127.0.0.1:{t.server_address[1]}", right[2])
            seen = visit(window, f"https://127.0.0.1:{t.server_address[1]}/", t, None)
            time.sleep(2)
            seen["after"] = state(window)
            results["trusted impostor"] = seen
            # Windows trusting it is what this is about: if it didn't, the certificate event refused it instead.
            results["trusted impostor answered its first request"] = bool(seen["served"])
            c["a certificate Windows trusts, with another key, is left and the app told"] = (
                seen["told"] >= 1 and not loaded(seen["after"], "trusted"))
    except Exception as exc:  # noqa: BLE001
        results["error"] = repr(exc)
    finally:
        if root is not None:
            gone = subprocess.run(["certutil", "-delstore", "Root", "Syntropy Health pin check (temporary)"],
                                  capture_output=True, text=True)
            results["root_removed"] = gone.returncode == 0
        finish()


def finish() -> None:
    OUT.write_text(json.dumps(results, indent=1))
    print(json.dumps(results, indent=1), flush=True)
    ok = results["checks"] and all(results["checks"].values()) and "error" not in results
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    KEYS = windows_window.KeyChecks()
    # The app's own rules, as DesktopApp.guard_windows_window sets them up, with the joined server this script names.
    windows_window.guard_edge(edgechromium.EdgeChrome, edgechromium, lambda url: None, lambda message: None,
                              pinned=lambda: JOINED["site"], keys=KEYS)

    def give_up() -> None:
        results["error"] = results.get("error") or "timed out"
        finish()

    threading.Timer(180, give_up).start()
    win = webview.create_window("Pin check", html="<p>starting</p>", width=420, height=260)
    webview.start(run, win, private_mode=True)
