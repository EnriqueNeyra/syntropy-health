"""Send feedback: from Settings, the person menu and the phone's More sheet. Nothing written is lost, and what's said about
whether it went is true. The relay is a stand-in on this computer."""
from __future__ import annotations

import json
import re
import threading
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core.config import APP_VERSION
from tests.e2e.conftest import Server, Session, seed
from tests.test_feedback import Relay

WORDS = "The trend chart is upside down.\nIt comes back after a reload."
PRIVACY = "https://health.syntropylabs.io/privacy/"


@pytest.fixture(scope="module")
def relay():
    stand_in = Relay()
    yield stand_in
    stand_in.server.shutdown()
    stand_in.server.server_close()


@pytest.fixture(scope="module")
def server(tmp_path_factory, relay):
    s = Server(tmp_path_factory.mktemp("feedback"), {"SYNTROPY_FEEDBACK_URL": relay.url, "SYNTROPY_RELAY_KEY": "test-relay-key"})
    seed(s, simulated=False).close()
    yield s
    s.stop()


@pytest.fixture(autouse=True)
def _starts_well(relay):
    relay.starts_well()


def _open(page) -> None:
    page.locator('[data-action="feedback"]').click()
    page.wait_for_selector("#fb-words")


def _refusals(session) -> list[str]:
    """What went wrong on the page, apart from the browser's own line about an answer that wasn't a yes."""
    return [e for e in session.errors if "Failed to load resource" not in e]


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_what_goes_is_on_the_page_first(browser, server, relay, width):
    s = Session(browser, server, width=width)
    page = s.open("#/settings/general")
    assert not relay.asked      # nor does Syntropy Labs hear anything before it's opened
    _open(page)
    text, small = page.locator(".modal").inner_text(), page.locator(".fb-along").inner_text()
    privacy = page.locator(".modal").get_by_role("link").get_attribute("href")
    assert page.locator("[data-send]").is_disabled()
    page.fill("#fb-words", WORDS)
    page.fill("#fb-email", "sam@example.com")
    page.locator("[data-send]").click()
    page.wait_for_selector(".toast.good")
    page.wait_for_selector(".modal", state="detached")
    (_, body), = relay.got
    assert body["words"] == WORDS and body["email"] == "sam@example.com"
    for shown in ("version", "install", "system", "browser"):
        assert body[shown] and body[shown] in text
    assert set(body) == {"id", "words", "email", "version", "install", "system", "browser"}
    assert "Leave out names and health details." in text
    # One line of small print, with the way to the rest of it.
    assert small == f"Sent with it: Syntropy Health {body['version']}, {body['install']}, {body['system']}, {body['browser']}. Privacy" and privacy == PRIVACY
    # Sent is done: the next one starts empty, as another message.
    _open(page)
    assert page.input_value("#fb-words") == "" and page.input_value("#fb-email") == ""
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal", state="detached")
    assert s.errors == []
    s.close()


@pytest.mark.parametrize("width, opener", [("desktop", "#profile-btn"), ("phone", "#mobile-nav [data-action=more]")])
def test_while_its_closed_the_report_on_github_opens_instead(browser, server, relay, width, opener):
    """The relay is older than the server, off, or can't be reached: the form would only ever refuse."""
    s = Session(browser, server, width=width)
    page = s.open("#/settings/general")
    for closed in (lambda r: relay.say(r, 200, {"open": False}), lambda r: relay.say(r, 404, b"Not found"), lambda r: r.connection.close()):
        relay.is_open = closed
        page.locator('[data-action="feedback"]').click()
        assert _report(page)["version"] == APP_VERSION and not page.locator("#fb-words").count()
        page.keyboard.press("Escape")
        page.wait_for_selector(".modal", state="detached")
    page.locator(opener).click()
    page.locator(".popover [data-feedback]").click()
    assert _report(page)["version"] == APP_VERSION and not relay.got and s.errors == []
    s.close()


def test_what_was_written_can_be_copied_when_it_closed_meanwhile(browser, server, relay):
    s = Session(browser, server)
    page = s.open("#/settings/general")
    _open(page)
    page.fill("#fb-words", WORDS)
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal", state="detached")
    relay.is_open = lambda r: relay.say(r, 200, {"open": False})
    page.locator('[data-action="feedback"]').click()
    _report(page)
    assert page.locator("[data-copy-words]").is_visible()
    s.close()


@pytest.mark.parametrize("opener, item", [(None, '[data-action="feedback"]'), ("#profile-btn", ".popover [data-feedback]")])
def test_a_slow_answer_shows_that_something_is_happening(browser, server, relay, opener, item):
    s = Session(browser, server)
    page = s.open("#/settings/general")
    # Held in the browser until it's let go below: the server itself gives up on the relay after three seconds.
    held = []
    page.route("**/api/feedback", held.append)
    if opener:
        page.locator(opener).click()
    page.locator(item).focus()
    page.keyboard.press("Enter")
    page.wait_for_selector(f'{item}[aria-busy="true"]')
    page.keyboard.press("Enter")      # impatient: still one dialog
    held[0].continue_()
    page.wait_for_selector("#fb-words")
    assert page.locator(".modal").count() == 1 and len(held) == 1 and len(relay.asked) == 1
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal", state="detached")
    page.wait_for_selector(f"{opener or item}:focus")      # the keyboard is back where it was
    assert s.errors == []
    s.close()


def test_what_was_written_outlives_a_relay_thats_down(browser, server, relay):
    s = Session(browser, server)
    page = s.open("#/settings/general")
    relay.answer = lambda r: relay.say(r, 503, {"error": "closed"})
    _open(page)
    page.fill("#fb-words", WORDS)
    page.locator("[data-send]").click()
    page.wait_for_selector("#fb-problem .banner")
    assert "It wasn't sent." in page.locator("#fb-problem").inner_text() and page.locator("[data-send]").inner_text() == "Try again"
    # Closed, somewhere else and back again: it's still there.
    page.locator("[data-cancel]").click()
    page.wait_for_selector(".modal", state="detached")
    s.open("#/overview")
    page = s.open("#/settings/general")
    _open(page)
    assert page.input_value("#fb-words") == WORDS
    # The answer got lost, so nobody can say. The same message again has the same id, and the relay keeps one of it.
    relay.answer = lambda r: r.connection.close()
    page.locator("[data-send]").click()
    page.wait_for_selector("#fb-problem .banner")
    assert "It may not have been sent." in page.locator("#fb-problem").inner_text() and "won't send it twice" in page.locator("#fb-problem").inner_text()
    relay.answer = lambda r: relay.say(r, 200, {"ok": True})
    page.locator("[data-send]").click()
    page.wait_for_selector(".toast.good")
    assert len({body["id"] for _, body in relay.got}) == 1 and len(relay.got) == 3
    # Changed words are another message.
    _open(page)
    page.fill("#fb-words", "Something else.")
    page.locator("[data-send]").click()
    page.wait_for_selector(".modal", state="detached")
    assert relay.got[-1][1]["id"] != relay.got[0][1]["id"]
    assert _refusals(s) == []
    s.close()


def test_closing_it_while_its_being_sent_doesnt_hide_that_it_wasnt(browser, server, relay):
    s = Session(browser, server)
    page = s.open("#/settings/general")
    held = threading.Event()

    def later(r) -> None:
        held.wait(10)
        relay.say(r, 429, {"error": "full"})
    relay.answer = later
    _open(page)
    page.fill("#fb-words", WORDS)
    page.locator("[data-send]").click()
    page.wait_for_selector('[data-send][aria-busy="true"]')
    page.keyboard.press("Escape")
    page.wait_for_selector(".modal", state="detached")
    held.set()
    page.wait_for_selector(".toast.bad")
    assert "wasn't sent" in page.locator(".toast.bad").inner_text()
    _open(page)
    assert page.input_value("#fb-words") == WORDS and _refusals(s) == []
    s.close()


def test_a_wrong_address_is_said_beside_it_and_nothing_goes(browser, server, relay):
    s = Session(browser, server)
    page = s.open("#/settings/general")
    _open(page)
    page.fill("#fb-words", WORDS)
    page.fill("#fb-email", "sam@example")
    page.keyboard.press("Enter")
    page.wait_for_selector('#fb-email[aria-invalid="true"]')
    assert "Check this address" in page.locator("#fb-email-wrong").inner_text() and page.evaluate("document.activeElement.id") == "fb-email" and not relay.got
    page.fill("#fb-email", "")
    assert not page.locator("#fb-email-wrong").is_visible() and page.get_attribute("#fb-email", "aria-invalid") is None
    page.keyboard.press("Enter")
    page.wait_for_selector(".toast.good")
    assert relay.got[0][1]["email"] == "" and s.errors == []
    s.close()


def test_a_long_message_says_how_much_room_is_left(browser, server):
    s = Session(browser, server)
    page = s.open("#/settings/general")
    _open(page)
    page.fill("#fb-words", "a" * 3000)
    assert not page.locator("#fb-left").is_visible()
    page.fill("#fb-words", "a" * 3999)
    assert page.locator("#fb-left").inner_text() == "1 character left"
    s.close()


@pytest.mark.parametrize("width, opener", [("desktop", "#profile-btn"), ("phone", "#mobile-nav [data-action=more]")])
def test_its_in_the_menu_too(browser, server, width, opener):
    s = Session(browser, server, width=width)
    page = s.open("#/overview")
    page.locator(opener).click()
    page.locator(".popover [data-feedback]").click()
    page.wait_for_selector("#fb-words")
    assert not page.locator(".popover:not(.closing)").count()
    page.wait_for_selector("#fb-words:focus")
    assert s.errors == []
    s.close()


def _report(page) -> dict[str, str]:
    link = page.locator(".modal [data-go]")
    link.wait_for()
    assert "noreferrer" in link.get_attribute("rel")
    url = urlsplit(link.get_attribute("href"))
    assert (url.scheme, url.netloc, url.path, url.fragment) == ("https", "github.com", "/EnriqueNeyra/syntropy-health/issues/new", "")
    return {k: v[0] for k, v in parse_qs(url.query, strict_parsing=True).items()}


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_github_is_the_other_way_and_gets_none_of_the_words(browser, server, relay, width):
    s = Session(browser, server, width=width)
    page = s.open("#/settings/general")
    _open(page)
    page.fill("#fb-words", WORDS)
    page.locator("[data-github]").click()
    filled = _report(page)
    assert filled.pop("version") == APP_VERSION and filled.pop("template") == "bug_report.yml" and filled.pop("install") == "From a clone (scripts/run.sh)"
    name = {"chromium": "Chrome", "webkit": "Safari", "firefox": "Firefox"}[browser.browser_type.name]
    assert re.fullmatch(name + r" on (Mac|Linux|Windows), server on (macOS [\d.]+|Linux|Windows \w+)", filled.pop("browser")) and filled == {}
    text = page.get_by_role("dialog", name="Report on GitHub").inner_text()
    assert "Reports on GitHub are public" in text and "health information" in text and APP_VERSION in text and "In the window" in text
    assert page.locator("[data-copy-words]").is_visible() and not relay.got
    page.get_by_role("dialog", name="Report on GitHub").locator("[data-cancel]").click()
    page.wait_for_selector(".modal", state="detached")
    _open(page)
    assert page.input_value("#fb-words") == WORDS and s.errors == []
    s.close()


@pytest.mark.parametrize("agent, words", [
    ("Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 Chrome/143.0 Mobile Safari/537.36 SyntropyHealthApp/1.0.0 SyntropyNav/1 SyntropyAndroid/1", "The Android app 1.0.0"),
    ("Something nobody has heard of, belonging to Alex", ""),
])
def test_only_words_it_knows_describe_the_browser(browser, server, relay, agent, words):
    s = Session(browser, server, width="phone", user_agent=agent)
    page = s.open("#/settings/general")
    _open(page)
    page.fill("#fb-words", WORDS)
    page.locator("[data-send]").click()
    page.wait_for_selector(".modal", state="detached")
    assert relay.got[0][1]["browser"] == words and "Alex" not in json.dumps(relay.got[0][1])
    _open(page)
    page.locator("[data-github]").click()
    where = _report(page)["browser"]
    assert where.startswith(f"{words}, server on " if words else "server on ") and "Alex" not in where
    s.close()


IPHONE_APP = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) SyntropyHealthApp/2.2.1 SyntropyNav/1"


def test_the_iphone_app_offers_an_email_and_has_no_form(browser, server, relay):
    """In the App Store it says that it collects nothing, and Apple counts a form in a page it shows."""
    s = Session(browser, server, width="phone", user_agent=IPHONE_APP)
    page = s.open("#/settings/general")
    page.locator('[data-action="feedback"]').click()
    mail = page.get_by_role("link", name="Write an email")
    mail.wait_for()
    assert not page.locator(".modal input, .modal textarea, [data-send]").count()
    url = urlsplit(mail.get_attribute("href"))
    assert (url.scheme, url.path) == ("mailto", "contact@syntropylabs.io") and "+" not in url.query      # a mail app shows a plus as a plus
    written = {k: v[0] for k, v in parse_qs(url.query, strict_parsing=True).items()}
    text = page.locator(".modal").inner_text()
    assert set(written) == {"subject", "body"} and written["body"].startswith("\r\n\r\n")
    along = written["body"].strip()
    assert along.startswith(f"Syntropy Health {APP_VERSION}, ") and along.endswith(", The iPhone app 2.2.1") and len(along.split(", ")) == 4
    for shown in ("contact@syntropylabs.io", "Leave out names and health details.", f"Sent with it: {along}. Privacy"):
        assert shown in text
    assert page.locator(".modal").get_by_role("link", name="Privacy").get_attribute("href") == PRIVACY
    # The tap is the link's own: the app opens the mail app for that and for nothing a page does by itself.
    page.evaluate("document.addEventListener('click', (e) => { window.prevented = e.defaultPrevented; e.preventDefault(); })")
    mail.click()
    assert page.evaluate("window.prevented") is False and mail.is_visible()
    page.locator("[data-github]").click()
    assert _report(page)["browser"].startswith("The iPhone app 2.2.1, server on ")
    assert not relay.asked and not relay.got and s.errors == []
    s.close()


def test_a_copy_from_the_source_goes_straight_to_github(browser, fresh_server):
    seed(fresh_server, simulated=False).close()
    s = Session(browser, fresh_server)
    page = s.open("#/settings/general")
    page.locator('[data-action="feedback"]').click()
    assert _report(page)["version"] == APP_VERSION and not page.locator("#fb-words").count() and s.errors == []
    s.close()
