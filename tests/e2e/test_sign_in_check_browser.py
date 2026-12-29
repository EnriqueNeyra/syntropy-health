"""The weekly sign-in check's second look, in a real Chrome (scripts/check_sign_in.py)."""
from __future__ import annotations

import asyncio
import ssl
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from ipaddress import ip_address

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.x509.oid import NameOID

from app.core import config
from scripts.check_sign_in import Result, browser_pass

BACK = f"{config.DEFAULT_RELAY_URL}?error=invalid_scope"
PAGES = {"/script": f"<title>One moment</title><script>location.href = '{BACK}'</script>",
         "/sign-in": "<title>Sign in</title><form><input type=password></form>"}


class Portal(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(302 if self.path == "/redirect" else 200)
        self.send_header("Location", BACK)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGES.get(self.path, "").encode())

    def log_message(self, *_: object) -> None:
        pass


def look(server: HTTPServer, scheme: str, path: str) -> Result:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        result = Result("blocked", "", "https://fhir.example.org", ["A"], start_url=f"{scheme}://127.0.0.1:{server.server_port}/{path}")
        with ThreadPoolExecutor(1) as apart:      # the other tests' browser has this thread's event loop
            assert apart.submit(lambda: asyncio.run(browser_pass([result], config.DEFAULT_RELAY_URL))).result(60) is None
        return result
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("path, status", [("redirect", "rejected"), ("script", "rejected"), ("sign-in", "ok")])
def test_being_sent_back_to_us_is_a_refusal_in_chrome_too(browser, path, status):
    """Our address passes a browser on to Syntropy Health on this computer, which looked like a page with nothing wrong."""
    result = look(HTTPServer(("127.0.0.1", 0), Portal), "http", path)
    assert result.status == status and (status == "ok" or "error=invalid_scope" in result.detail), result


def test_a_certificate_only_this_chrome_doesnt_know_is_no_broken_portal(browser, tmp_path):
    """Three health systems whose sign-in works were about to be shown as broken: GitHub's Chrome didn't have an authority's middle certificate."""
    key, name, now = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")]), datetime.now(UTC)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
                   .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=30))
                   .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), False).sign(key, hashes.SHA256()))
    (tmp_path / "both.pem").write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()) + certificate.public_bytes(Encoding.PEM))
    secure = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    secure.minimum_version = ssl.TLSVersion.TLSv1_2
    secure.load_cert_chain(tmp_path / "both.pem")
    server = HTTPServer(("127.0.0.1", 0), Portal)
    server.socket = secure.wrap_socket(server.socket, server_side=True)
    result = look(server, "https", "sign-in")
    assert result.status == "unclear" and "certificate" in result.detail, result
