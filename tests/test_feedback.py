"""Send feedback, on the server: what goes to the relay and nothing more, and a true answer about whether it went."""
from __future__ import annotations

import json
import logging
import socket
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.api import feedback
from app.core import config
from app.core.tries import Tries
from tests.conftest import CSRF, RELAY_KEY
from tests.test_exposure import _join, _person, _signed_in_owner

ID = "0123456789abcdef" * 2
WORDS = "The trend chart is upside down."


class Relay:
    """Stands in for cloudflare-worker/feedback.js on this computer."""

    def __init__(self) -> None:
        self.got: list[tuple[dict, dict]] = []
        self.asked: list[tuple[str, dict]] = []      # whether it's open, by whom
        self.starts_well()
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                relay.asked.append((self.path, dict(self.headers)))
                relay.is_open(self)

            def do_POST(self) -> None:
                relay.got.append((dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                relay.answer(self)

            def log_message(self, *_: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/feedback"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def starts_well(self) -> None:
        self.got.clear()
        self.asked.clear()
        self.answer: Callable[[BaseHTTPRequestHandler], None] = lambda r: self.say(r, 200, {"ok": True})
        self.is_open: Callable[[BaseHTTPRequestHandler], None] = lambda r: self.say(r, 200, {"open": True})

    @staticmethod
    def say(request: BaseHTTPRequestHandler, status: int, body: object) -> None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        request.send_response(status)
        request.send_header("Content-Length", str(len(data)))
        request.end_headers()
        request.wfile.write(data)


@pytest.fixture
def relay(monkeypatch):
    stand_in = Relay()
    monkeypatch.setenv("SYNTROPY_FEEDBACK_URL", stand_in.url)
    monkeypatch.setenv("SYNTROPY_RELAY_KEY", RELAY_KEY)
    monkeypatch.setattr(feedback, "_tries", Tries(limit=20, window=3600))
    yield stand_in
    stand_in.server.shutdown()
    stand_in.server.server_close()


def send(client, **more):
    r = client.post("/api/feedback", json={"id": ID, "words": WORDS, "browser": "Chrome on Mac", **more})
    return r.status_code, r.json()


def test_only_whats_on_the_page_goes(client, relay):
    about = client.get("/api/feedback").json()
    assert about["available"] is True and about["version"] == config.APP_VERSION
    assert send(client, words=f"  {WORDS}\n", email="sam@example.com") == (200, {"sent": True})
    (headers, body), = relay.got
    assert body == {"id": ID, "words": WORDS, "email": "sam@example.com", "version": about["version"], "install": about["install"], "system": about["system"],
                    "browser": "Chrome on Mac"}
    # Nor does this server say anything about itself on the way: no name, no address, no cookie.
    assert headers[config.RELAY_KEY_HEADER] == RELAY_KEY
    assert set(map(str.lower, headers)) <= {"host", "accept", "accept-encoding", "connection", "user-agent", "content-length", "content-type", config.RELAY_KEY_HEADER.lower()}


def test_opening_it_asks_the_relay_and_says_nothing_about_anyone(client, relay):
    for path in ("/api/status", "/api/settings", "/api/preferences"):
        client.get(path)
    assert not relay.asked      # nothing does before that
    assert client.get("/api/feedback").json()["available"] is True
    (path, headers), = relay.asked
    assert path == "/feedback" and headers[config.RELAY_KEY_HEADER] == RELAY_KEY and not relay.got
    assert set(map(str.lower, headers)) <= {"host", "accept", "accept-encoding", "connection", "user-agent", config.RELAY_KEY_HEADER.lower()}


@pytest.mark.parametrize("status, body", [(200, {"open": False}), (404, b"Not found"), (405, {"error": "method"}), (500, {"error": "relay_error"}), (200, b"<html>a hotel's sign-in page</html>"),
                                          (200, []), (200, {"open": "yes"}), (302, b"")])
def test_a_relay_that_isnt_taking_any_opens_the_report_on_github(client, relay, status, body):
    relay.is_open = lambda r: relay.say(r, status, body)
    about = client.get("/api/feedback").json()
    assert about["available"] is False and about["version"] == config.APP_VERSION and "log" in about


def test_so_does_one_that_refuses_the_connection(client, relay, monkeypatch):
    monkeypatch.setenv("SYNTROPY_FEEDBACK_URL", "http://127.0.0.1:9/feedback")
    assert client.get("/api/feedback").json()["available"] is False


@pytest.mark.parametrize("stuck", ["the name", "every address", "the answer", "the rest of the answer"])
def test_wherever_it_gets_stuck_its_waited_for_once(client, relay, monkeypatch, stuck):
    """A firewall that drops what's sent holds up each step, and each of the relay's addresses, as long as it's let."""
    assert feedback.ASK_SECONDS == 3
    monkeypatch.setattr(feedback, "ASK_SECONDS", 1)
    done, full, real = threading.Event(), socket.socket(), socket.getaddrinfo
    monkeypatch.setenv("SYNTROPY_FEEDBACK_URL", "http://localhost:4430/feedback")

    def look_up(host, *args, **more):
        if host not in ("localhost", b"localhost"):
            return real(host, *args, **more)
        if stuck == "the name":
            done.wait(20)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", full.getsockname())] * 8
    waiting = []
    if stuck in ("the name", "every address"):
        full.bind(("127.0.0.1", 0))
        full.listen(0)      # and nobody takes a call: once a few wait, the next ones hear nothing
        for _ in range(8):
            waiting.append(caller := socket.socket())
            caller.setblocking(False)
            caller.connect_ex(full.getsockname())
        monkeypatch.setattr(socket, "getaddrinfo", look_up)
    else:
        monkeypatch.setenv("SYNTROPY_FEEDBACK_URL", relay.url)

        def slowly(r) -> None:
            if stuck == "the rest of the answer":
                r.send_response(200)
                r.send_header("Content-Length", "40")
                r.end_headers()
            for _ in range(20):
                if done.wait(0.5):
                    return
                if stuck == "the rest of the answer":
                    r.wfile.write(b" ")
        relay.is_open = slowly
    began = time.monotonic()
    assert client.get("/api/feedback").json()["available"] is False
    took = time.monotonic() - began
    done.set()
    for each in (full, *waiting):
        each.close()
    assert took < 6      # 1 second, and room for a busy computer
    assert took > 0.9 or stuck == "every address"      # Windows refuses those rather than leave them waiting


def test_an_invited_person_can_send_it_and_isnt_told_where_the_log_is(raw_client, relay):
    owner = _signed_in_owner(raw_client)
    maria, _ = _join(owner, _person(owner, "Maria"))
    assert "log" in owner.get("/api/feedback").json() and "log" not in maria.get("/api/feedback").json()
    assert send(maria) == (200, {"sent": True}) and "Maria" not in json.dumps(relay.got)


def test_nobody_signed_out_can_send_anything(client, relay):
    client.cookies.clear()
    assert send(client)[0] == 401 and client.get("/api/feedback").status_code == 401
    assert client.post("/api/feedback", json={"id": ID, "words": WORDS}, headers={**CSRF, "X-Requested-With": ""}).status_code in (401, 403) and not relay.got


@pytest.mark.parametrize("agent", [
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) SyntropyHealthApp/2.2.1 SyntropyNav/1",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) SyntropyHealthApp/2.3.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) SyntropyHealthApp/2.2.1 SyntropyNav/1"], ids=["iphone", "sign-in", "ipad"])
def test_nothing_from_the_iphone_app_reaches_the_relay(client, relay, agent):
    """Its page in the App Store says that it collects nothing. That has to be true of every version, whatever page it has open."""
    client.headers["User-Agent"] = agent
    about = client.get("/api/feedback").json()
    assert about["available"] is False and about["version"] == config.APP_VERSION and not relay.asked
    status, said = send(client)
    assert status == 403 and said["maybe"] is False and "contact@syntropylabs.io" in said["detail"] and not relay.got


def test_nor_does_what_says_its_from_there(client, relay):
    """Behind a proxy that puts another name on what it passes on."""
    assert send(client, browser="The iPhone app 2.2.1")[0] == 403 and not relay.got


@pytest.mark.parametrize("agent, browser", [
    ("Mozilla/5.0 (Linux; Android 16; Pixel 9; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/143.0 Mobile Safari/537.36 SyntropyHealthApp/1.0.0 SyntropyNav/1 SyntropyAndroid/1", "The Android app 1.0.0"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.7 Mobile/15E148 Safari/604.1", "Safari on iPhone")])
def test_an_android_phone_and_an_iphones_browser_send_it_as_a_computer_does(client, relay, agent, browser):
    client.headers["User-Agent"] = agent
    assert client.get("/api/feedback").json()["available"] is True
    assert send(client, browser=browser) == (200, {"sent": True}) and relay.got[0][1]["browser"] == browser


@pytest.mark.parametrize("more", [{"words": ""}, {"words": " \n"}, {"words": "a" * 4001}, {"id": "5"}, {"id": ID.upper()}, {"email": "sam"}, {"email": "a@b.co, c@d.co"},
                                  {"email": f"{'a' * 250}@b.co"}, {"words": None}])
def test_what_the_relay_wouldnt_take_isnt_sent(client, relay, more):
    status, said = send(client, **more)
    assert status == 422 and not relay.got and "input" not in json.dumps(said)


def test_a_browsers_own_text_isnt_passed_on(client, relay):
    for browser in ("Mozilla/5.0 (belongs to Alex)", "the alex app", 5, "Chrome on Mac\nx"):
        assert send(client, browser=browser)[0] == 200
    assert [body["browser"] for _, body in relay.got] == [""] * 4
    relay.got.clear()
    names = ["The Android app 1.0.0", "The Windows app", "Safari on iPhone", "Chrome on ChromeOS", "Edge", "Linux"]
    assert all(send(client, browser=name)[0] == 200 for name in names) and [body["browser"] for _, body in relay.got] == names


def test_half_an_emoji_doesnt_stop_the_rest(client, relay):
    r = client.post("/api/feedback", content=json.dumps({"id": ID, "words": "Broken \ud83d here"}), headers={"Content-Type": "application/json"})
    assert r.status_code == 200 and relay.got[0][1]["words"] == "Broken ? here"


@pytest.mark.parametrize("status, body, code, maybe, says", [
    (503, {"error": "closed"}, 503, False, "isn't taking feedback"), (404, b"Not found", 503, False, "isn't taking feedback"),      # a relay from before there was any
    (429, {"error": "too_many"}, 429, False, "in a day"), (429, {"error": "full"}, 429, False, "in a day"), (429, {"error": "too_fast"}, 429, False, "in a minute"),
    (403, {"error": "release_build_required"}, 503, False, "on GitHub"), (400, {"error": "invalid"}, 503, False, "on GitHub"),
    (500, {"error": "relay_error"}, 503, True, "at Syntropy Labs' end"), (502, b"<html>", 503, True, "at Syntropy Labs' end"),
    (200, b"<html>a hotel's sign-in page</html>", 503, True, "at Syntropy Labs' end"), (200, {"ok": "yes"}, 503, True, "at Syntropy Labs' end")])
def test_it_says_it_was_sent_only_when_the_relay_has_it(client, relay, status, body, code, maybe, says):
    relay.answer = lambda r: relay.say(r, status, body)
    got, said = send(client)
    assert (got, said["maybe"]) == (code, maybe) and says in said["detail"] and "sent" not in said


def test_offline_is_not_sent_and_a_lost_answer_is_maybe(client, relay, monkeypatch):
    relay.answer = lambda r: r.connection.close()
    status, said = send(client)
    assert status == 503 and said["maybe"] is True
    monkeypatch.setenv("SYNTROPY_FEEDBACK_URL", "http://127.0.0.1:9/feedback")
    status, said = send(client)
    assert status == 503 and said["maybe"] is False and "online" in said["detail"]


def test_the_log_doesnt_have_what_was_written(client, relay, caplog):
    caplog.set_level(logging.DEBUG)
    for answer in ((200, {"ok": True}), (400, {"error": WORDS}), (500, WORDS.encode())):
        relay.answer = lambda r, a=answer: relay.say(r, *a)
        send(client, email="sam@example.com")
    ours = "\n".join(r.getMessage() for r in caplog.records)
    assert "wasn't sent" in ours and WORDS not in ours and "sam@" not in ours


def test_one_account_cant_use_this_server_to_flood_it(client, relay):
    said = [send(client) for _ in range(22)]
    assert [status for status, _ in said] == [200] * 20 + [429] * 2 and len(relay.got) == 20
    assert "in an hour" in said[-1][1]["detail"]      # as long as its limit is


def test_a_copy_built_from_the_source_reports_on_github_and_asks_nobody(client, monkeypatch):
    monkeypatch.setattr(config, "relay_key", lambda: "")
    for kind in ("Client", "AsyncClient"):
        monkeypatch.setattr(feedback.httpx, kind, lambda **_: pytest.fail("it asked the relay"))
    assert client.get("/api/feedback").json()["available"] is False
    status, said = send(client)
    assert status == 503 and "GitHub" in said["detail"]
