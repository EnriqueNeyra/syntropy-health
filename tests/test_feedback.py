"""Send feedback, on the server: what goes to the relay and nothing more, and a true answer about whether it went."""
from __future__ import annotations

import json
import logging
import threading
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
        self.answer: Callable[[BaseHTTPRequestHandler], None] = lambda r: self.say(r, 200, {"ok": True})
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                relay.got.append((dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                relay.answer(self)

            def log_message(self, *_: object) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/feedback"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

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


def test_an_invited_person_can_send_it_and_isnt_told_where_the_log_is(raw_client, relay):
    owner = _signed_in_owner(raw_client)
    maria, _ = _join(owner, _person(owner, "Maria"))
    assert "log" in owner.get("/api/feedback").json() and "log" not in maria.get("/api/feedback").json()
    assert send(maria) == (200, {"sent": True}) and "Maria" not in json.dumps(relay.got)


def test_nobody_signed_out_can_send_anything(client, relay):
    client.cookies.clear()
    assert send(client)[0] == 401 and client.get("/api/feedback").status_code == 401
    assert client.post("/api/feedback", json={"id": ID, "words": WORDS}, headers={**CSRF, "X-Requested-With": ""}).status_code in (401, 403) and not relay.got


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
    names = ["The iPhone app 2.2.1", "The Windows app", "Safari on iPhone", "Chrome on ChromeOS", "Edge", "Linux"]
    assert all(send(client, browser=name)[0] == 200 for name in names) and [body["browser"] for _, body in relay.got] == names


def test_half_an_emoji_doesnt_stop_the_rest(client, relay):
    r = client.post("/api/feedback", content=json.dumps({"id": ID, "words": "Broken \ud83d here"}), headers={"Content-Type": "application/json"})
    assert r.status_code == 200 and relay.got[0][1]["words"] == "Broken ? here"


@pytest.mark.parametrize("status, body, code, maybe, says", [
    (503, {"error": "closed"}, 503, False, "isn't taking feedback"), (404, b"Not found", 503, False, "isn't taking feedback"),      # a relay from before there was any
    (429, {"error": "too_many"}, 429, False, "tomorrow"), (429, {"error": "full"}, 429, False, "tomorrow"),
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
    said = [send(client)[0] for _ in range(22)]
    assert said == [200] * 20 + [429] * 2 and len(relay.got) == 20


def test_a_copy_built_from_the_source_reports_on_github(client, monkeypatch):
    monkeypatch.setattr(config, "relay_key", lambda: "")
    assert client.get("/api/feedback").json()["available"] is False
    status, said = send(client)
    assert status == 503 and "GitHub" in said["detail"]
