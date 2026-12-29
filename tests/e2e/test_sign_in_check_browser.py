"""The weekly sign-in check's second look, in a real Chrome (scripts/check_sign_in.py)."""
from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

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


@pytest.mark.parametrize("path, status", [("redirect", "rejected"), ("script", "rejected"), ("sign-in", "ok")])
def test_being_sent_back_to_us_is_a_refusal_in_chrome_too(browser, path, status):
    """Our address passes a browser on to Syntropy Health on this computer, which looked like a page with nothing wrong."""
    server = HTTPServer(("127.0.0.1", 0), Portal)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        result = Result("unclear", "", "https://fhir.example.org", ["A"], start_url=f"http://127.0.0.1:{server.server_port}/{path}")
        with ThreadPoolExecutor(1) as apart:      # the other tests' browser has this thread's event loop
            assert apart.submit(lambda: asyncio.run(browser_pass([result], config.DEFAULT_RELAY_URL))).result(60) is None
        assert result.status == status and (status == "ok" or "error=invalid_scope" in result.detail), result
    finally:
        server.shutdown()
        server.server_close()
