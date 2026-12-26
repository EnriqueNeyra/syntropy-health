"""What a page may do in the app's window (desktop/sites.py), and the Windows window's handling of WebView2's events
(desktop/windows_window.py), checked against stand-ins since WebView2 only exists on Windows."""

from __future__ import annotations

import enum
import json
import sys
import threading
import webbrowser
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "desktop"))
import own_pages  # noqa: E402
import sites  # noqa: E402
import windows_window  # noqa: E402


@pytest.fixture
def opened(monkeypatch):
    """webbrowser.open, guarded the way the app guards it, recording what got through."""
    got: list[str] = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: (got.append(url), True)[1])
    sites.guard_external_links()
    return got


@pytest.mark.parametrize("url", ["ssh://evil.example/", "smb://evil.example/share", "vscode://file/etc/hosts", "javascript:alert(1)",
                                 "file:///etc/passwd", "x-apple.systempreferences:com.apple.preference.security",
                                 "ms-settings:", "search-ms:query=x", "calculator:", "", "data:text/html,x"])
def test_only_web_and_mail_links_leave_the_window(opened, url):
    assert webbrowser.open(url) is False
    assert opened == []


@pytest.mark.parametrize("url", ["https://health.syntropylabs.io/docs/", "http://localhost:8000", "HTTPS://example.test", "mailto:a@example.test"])
def test_web_and_mail_links_still_open(opened, url):
    assert webbrowser.open(url) is True
    assert opened == [url]


def test_a_pages_link_also_takes_a_click(opened):
    acted = {"now": False}
    pages = sites.only_when_clicked(lambda: acted["now"])
    assert pages.open("https://example.test/") is False
    acted["now"] = True
    assert pages.open("https://example.test/") is True
    assert pages.open("ssh://evil.example/") is False
    assert opened == ["https://example.test/"]


HOME = "http://localhost:8000"


@pytest.mark.parametrize("url,away", [
    ("http://localhost:8000/#/sources", False), ("http://127.0.0.1:8000/", False),
    ("http://localhost:8001/", True), ("https://localhost:8000/", True), ("https://mychart.example.org/login", True),
    ("blob:http://evil.example/abc", True), ("blob:http://localhost:8000/abc", True),
    ("about:blank", True), ("data:text/html,hello", True), ("file:///etc/passwd", True), ("http://[bad", True), (None, False)])
def test_anything_but_the_apps_own_origin_is_another_site(url, away):
    assert sites.Location(lambda: HOME).is_away(url) is away


def test_the_apps_own_page_counts_as_home_only_until_the_next_address():
    location = sites.Location(lambda: HOME)
    location.showing_own_page()
    assert location.is_away("about:blank") is False       # Windows reports this for a page the app wrote
    assert location.is_away("file:///Applications/Syntropy Health.app/") is False       # and a Mac this
    assert location.is_away("https://mychart.example.org/") is True
    assert location.is_away("about:blank") is True        # that site, sending itself to a blank page


def test_a_blob_page_is_never_the_apps_own():
    # A site whose page is about to be replaced by "didn't open" can still get a page of its own in first.
    location = sites.Location(lambda: HOME)
    location.showing_own_page()
    assert location.is_away("blob:https://evil.example/abc") is True


def test_joined_server_is_home_and_this_computer_isnt():
    location = sites.Location(lambda: "http://mac-mini.tail1234.ts.net:8000")
    assert location.is_away("http://mac-mini.tail1234.ts.net:8000/#/overview") is False
    assert location.is_away("http://localhost:8000/") is True


@pytest.mark.parametrize("url,name", [("https://MyChart.example.org/login?a=b", "mychart.example.org"),
                                      ("blob:https://evil.example/abc", "evil.example"),
                                      ("about:blank", "A page with no address"), ("data:text/html,x", "A page with no address")])
def test_the_title_names_the_site(url, name):
    assert sites.site_name(url) == name


def test_own_page_token():
    assert sites.is_own_page_token(sites.OWN_PAGE_TOKEN)
    for wrong in (None, "", "x", 3, [sites.OWN_PAGE_TOKEN]):
        assert not sites.is_own_page_token(wrong)


def test_own_pages_reach_the_app_on_both_systems_and_escape_what_they_show():
    page = own_pages.problem_page("<script>bad</script>", "damaged", "C:\\Users\\a&b", "x.log")
    assert "<script>bad" not in page and "a&amp;b" in page
    assert sites.OWN_PAGE_TOKEN in page and "webkit.messageHandlers.syntropyDesktop" in page and "chrome.webview.postMessage" in page
    for action in ("problem-retry", "problem-restore", "problem-fresh", "problem-folder", "problem-quit"):
        assert f"send('{action}')" in page
    newer = own_pages.problem_page("x", "too_new", "f", "l")
    assert "problem-latest" in newer and "problem-restore" not in newer and "problem-fresh" not in newer


# ---------------------------------------------------------------------------
# Windows, against stand-ins for WebView2
# ---------------------------------------------------------------------------

class FakeEdge:
    def __init__(self):
        self.url = None
        self.alerts = []
        self.pywebview_calls = 0

    def on_webview_ready(self, sender, args):
        self.ready = True

    def on_source_changed(self, sender, args):
        self.url = sender.Source

    def on_script_notify(self, sender, args):
        self.alerts.append(args.get_WebMessageAsJson())

    def on_new_window_request(self, sender, args):
        raise AssertionError("pywebview's handler opens anything")


class Event:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self


@pytest.fixture
def edge(monkeypatch):
    got = SimpleNamespace(sources=[], own=[], module=SimpleNamespace(js_bridge_call="pywebview's"), done=threading.Event())

    def own(message):
        got.own.append(message)
        got.done.set()

    cls = type("Edge", (FakeEdge,), {})
    windows_window.guard_edge(cls, got.module, got.sources.append, own)
    got.instance = cls()
    return got


def _message(value):
    return SimpleNamespace(get_WebMessageAsJson=lambda: json.dumps(value))


def _window_request(url, user):
    handled = []
    return handled, SimpleNamespace(set_Handled=handled.append, get_Uri=lambda: url, IsUserInitiated=user)


def test_windows_bridge_is_cut_off(edge):
    assert edge.module.js_bridge_call is sites.drop_bridge_call
    edge.instance.on_script_notify(None, _message(["pywebviewMoveWindow", "[3, 3]", "x"]))
    edge.instance.on_script_notify(None, _message(json.dumps({"type": "problem-quit"})))
    edge.instance.on_script_notify(None, _message(json.dumps({"type": "problem-quit", "token": "guess"})))
    assert edge.own == [] and edge.instance.alerts == []


def test_windows_listens_to_its_own_pages(edge):
    edge.instance.on_script_notify(None, _message(json.dumps({"type": "go-home", "token": sites.OWN_PAGE_TOKEN})))
    assert edge.done.wait(3)
    assert edge.own == [{"type": "go-home", "_own_page": True}]


def test_windows_keeps_alert_for_sign_in_pages(edge):
    edge.instance.on_script_notify(None, _message(["_pywebviewAlert", "\"Wrong password\"", "alert"]))
    assert len(edge.instance.alerts) == 1


def test_windows_new_window_needs_a_click_and_a_safe_scheme(edge, opened):
    handled, args = _window_request("https://example.test/script", False)
    edge.instance.on_new_window_request(None, args)
    assert handled == [True] and opened == []
    _, args = _window_request("https://example.test/clicked", True)
    edge.instance.on_new_window_request(None, args)
    _, args = _window_request("ssh://evil.example/", True)
    edge.instance.on_new_window_request(None, args)
    assert opened == ["https://example.test/clicked"]


def test_windows_refuses_external_schemes(edge):
    core = SimpleNamespace(LaunchingExternalUriScheme=Event())
    edge.instance.on_webview_ready(SimpleNamespace(CoreWebView2=core), SimpleNamespace(IsSuccess=True))
    args = SimpleNamespace(Cancel=False)
    core.LaunchingExternalUriScheme.handlers[0](None, args)
    assert args.Cancel is True


class _WindowState(enum.Enum):          # WinForms' FormWindowState, as far as the window uses it
    Normal = 0
    Maximized = 2


def _full_screen_window(edge, monkeypatch, state=_WindowState.Normal, shadow=True):
    """A pywebview window whose full screen does what pywebview's does to it: back from it, it's a normal window."""
    core = SimpleNamespace(ContainsFullScreenElementChanged=Event(), ContainsFullScreenElement=False)
    form = SimpleNamespace(is_fullscreen=False, toggles=0, WindowState=state, Bounds="as maximized", RestoreBounds="before",
                           pywebview_window=SimpleNamespace(shadow=shadow), frame=[])

    def toggle():
        form.is_fullscreen, form.toggles = not form.is_fullscreen, form.toggles + 1
        if not form.is_fullscreen:
            form.WindowState = _WindowState.Normal
    form.toggle_fullscreen = toggle
    monkeypatch.setattr(windows_window, "frame_drawn", lambda f, drawn: f.frame.append(drawn))
    edge.instance.form = form
    edge.instance.on_webview_ready(SimpleNamespace(CoreWebView2=core), SimpleNamespace(IsSuccess=True))
    return core, form, core.ContainsFullScreenElementChanged.handlers[0]


def test_windows_goes_full_screen_with_the_page_and_back(edge, monkeypatch):
    core, form, changed = _full_screen_window(edge, monkeypatch)
    core.ContainsFullScreenElement = True
    changed(core, None)
    changed(core, None)                                     # told again: it stays full screen
    assert form.is_fullscreen and form.toggles == 1
    assert form.frame == [False]                           # no see-through line round the screen
    core.ContainsFullScreenElement = False
    changed(core, None)
    assert not form.is_fullscreen and form.toggles == 2
    assert form.frame == [False, True] and form.WindowState is _WindowState.Normal and form.Bounds == "as maximized"
    form.toggle_fullscreen = lambda: 1 / 0                 # a window that can't: the page stays as it was
    core.ContainsFullScreenElement = True
    changed(core, None)


def test_windows_comes_back_from_full_screen_maximized_if_it_was(edge, monkeypatch):
    core, form, changed = _full_screen_window(edge, monkeypatch, state=_WindowState.Maximized)
    core.ContainsFullScreenElement = True
    changed(core, None)
    core.ContainsFullScreenElement = False
    changed(core, None)
    # Maximized again, over the size it had before it was maximized, as if full screen had never happened.
    assert form.WindowState is _WindowState.Maximized and form.Bounds == "before"


def test_windows_without_a_shadow_keeps_its_frame_in_full_screen(edge, monkeypatch):
    core, form, changed = _full_screen_window(edge, monkeypatch, shadow=False)
    core.ContainsFullScreenElement = True
    changed(core, None)
    core.ContainsFullScreenElement = False
    changed(core, None)
    assert form.toggles == 2 and form.frame == []


def test_windows_ready_survives_a_runtime_without_that_event(edge):
    edge.instance.on_webview_ready(SimpleNamespace(CoreWebView2=SimpleNamespace()), SimpleNamespace(IsSuccess=True))
    assert edge.instance.ready


def test_windows_says_when_the_web_view_wont_start():
    failed = threading.Event()
    reasons = []
    cls = type("Edge", (FakeEdge,), {})
    windows_window.guard_edge(cls, SimpleNamespace(), lambda url: None, lambda m: None,
                              lambda reason: (reasons.append(reason), failed.set()))
    cls().on_webview_ready(SimpleNamespace(), SimpleNamespace(IsSuccess=False, InitializationException="no runtime"))
    assert failed.wait(2) and reasons == ["no runtime"]


# The joined server's key. These certificates are made here, as a server nothing vouches for would have.

def _certificate_pem(key=None) -> tuple[str, str]:
    """(PEM, pin) of a new self-made certificate, for a new key or the one given."""
    import datetime

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    from app.core import tls
    key = key or ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Syntropy Health")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=30)).sign(key, hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.PEM).decode(), tls.pin_of(cert)


def _key():
    from cryptography.hazmat.primitives.asymmetric import ec
    return ec.generate_private_key(ec.SECP256R1())


JOINED = "https://192.168.1.20:8443"
RIGHT_KEY = _key()
RIGHT, RENEWED, WRONG = _certificate_pem(RIGHT_KEY), _certificate_pem(RIGHT_KEY), _certificate_pem()


class _Ordered(Event):
    """WebView2's event, noting when it's subscribed to."""

    def __init__(self, order):
        super().__init__()
        self.order = order

    def __iadd__(self, handler):
        self.order.append("certificates")
        return super().__iadd__(handler)
ACTIONS = SimpleNamespace(AlwaysAllow="AlwaysAllow", Cancel="Cancel", Default="Default")


@pytest.fixture
def devtools_answers(monkeypatch):
    """WebView2's DevTools protocol, as the post-load check asks it: what was asked, and the answer given."""
    got = SimpleNamespace(asked=[], answer=None, order=None)

    def ask(core, method, params, done):
        got.asked.append((method, json.loads(params)))
        if got.order is not None:
            got.order.append(method)
        done(got.answer)

    monkeypatch.setattr(windows_window, "devtools", ask)
    return got


@pytest.fixture
def pinned_edge(devtools_answers):
    """guard_edge with a joined server, and WebView2's certificate event as its handler gets it."""
    got = SimpleNamespace(refused=[], ready_order=[], keys=windows_window.KeyChecks())
    pinned = sites.PinnedServer(JOINED, RIGHT[1], lambda: got.refused.append(True))
    devtools_answers.order = got.ready_order
    module = SimpleNamespace(js_bridge_call=None, CoreWebView2ServerCertificateErrorAction=ACTIONS)
    cls = type("Edge", (FakeEdge,), {"on_webview_ready": lambda self, sender, args: got.ready_order.append("pywebview")})

    def which():
        if isinstance(got.site, Exception):
            raise got.site
        return got.site

    windows_window.guard_edge(cls, module, lambda url: None, lambda m: None, pinned=which, keys=got.keys)
    got.site = pinned
    core = SimpleNamespace(ServerCertificateErrorDetected=_Ordered(got.ready_order), LaunchingExternalUriScheme=Event(),
                           NavigationCompleted=Event(), NavigationStarting=Event())
    cls().on_webview_ready(SimpleNamespace(CoreWebView2=core), SimpleNamespace(IsSuccess=True))
    got.core = core
    got.check = core.ServerCertificateErrorDetected.handlers[0]
    got.asked_when_ready, devtools_answers.asked[:], devtools_answers.order = list(devtools_answers.asked), [], None

    def ask(url, pem):
        args = SimpleNamespace(RequestUri=url, ServerCertificate=SimpleNamespace(ToPemEncoding=lambda: pem), Action=ACTIONS.Default)
        got.check(None, args)
        return args.Action

    got.ask = ask
    return got


def test_windows_lets_the_joined_server_through_with_its_key(pinned_edge):
    assert pinned_edge.ready_order == ["certificates", "Network.enable", "pywebview"]      # before the first page starts loading
    assert pinned_edge.ask(f"{JOINED}/", RIGHT[0]) == "AlwaysAllow"
    assert pinned_edge.ask(f"{JOINED}/static/js/app.js?v=1", RIGHT[0]) == "AlwaysAllow"
    assert pinned_edge.refused == []


def test_windows_cancels_another_key_at_the_joined_servers_address(pinned_edge):
    assert pinned_edge.ask(f"{JOINED}/", WRONG[0]) == "Cancel"
    assert pinned_edge.ask(f"{JOINED}/", "not a certificate") == "Cancel"
    assert pinned_edge.refused == [True, True]


@pytest.mark.parametrize("url", ["https://192.168.1.20:8444/", "https://192.168.1.21:8443/", "https://mychart.example.org/",
                                 "http://192.168.1.20:8443/", "https://192.168.1.20/"])
def test_windows_leaves_every_other_sites_certificate_to_webview2(pinned_edge, url):
    # Even one showing the joined server's own certificate: only its address is let through.
    assert pinned_edge.ask(url, RIGHT[0]) == "Default"
    assert pinned_edge.ask(url, WRONG[0]) == "Default"
    assert pinned_edge.refused == []


def test_windows_without_a_joined_server_leaves_certificates_alone(pinned_edge):
    pinned_edge.site = None
    assert pinned_edge.ask(f"{JOINED}/", RIGHT[0]) == "Default"


def test_windows_cancels_when_its_check_goes_wrong(pinned_edge):
    # Default would be WebView2's warning page, not a refusal: once the address is the joined server's, anything that
    # goes wrong is Cancel.
    def broken():
        raise RuntimeError("no certificate")

    args = SimpleNamespace(RequestUri=f"{JOINED}/", ServerCertificate=SimpleNamespace(ToPemEncoding=broken), Action="Default")
    pinned_edge.check(None, args)
    assert args.Action == "Cancel" and pinned_edge.refused == [True]


def test_windows_cancels_when_it_cant_tell_which_server_or_address(pinned_edge):
    class Unreadable:
        @property
        def RequestUri(self):  # noqa: N802
            raise RuntimeError("gone")
        Action = "Default"

    args = Unreadable()
    pinned_edge.check(None, args)
    assert args.Action == "Cancel"
    pinned_edge.site = RuntimeError("the pairing can't be read")
    assert pinned_edge.ask(f"{JOINED}/", RIGHT[0]) == "Cancel"


@pytest.mark.parametrize("seen", ["https://192.168.1.20:8443/", "https://3232235796:8443/", "https://0xC0.0xA8.1.20:8443/",
                                  "https://0300.0250.01.024:8443/", "HTTPS://192.168.1.20:8443/x"])
def test_windows_knows_the_joined_server_in_any_spelling_of_its_address(pinned_edge, seen):
    assert pinned_edge.ask(seen, WRONG[0]) == "Cancel"
    assert pinned_edge.ask(seen, RIGHT[0]) == "AlwaysAllow"


@pytest.mark.parametrize("typed", ["3232235796:8443", "0xC0.0xA8.1.20:8443", "[FE80:0:0:0::1]:8443"])
def test_a_joined_server_typed_in_any_spelling_is_the_address_webview2_reports(typed):
    from app.services import joining
    pinned = sites.PinnedServer(joining.normalize(typed), RIGHT[1])
    reported = {"3232235796:8443": "https://192.168.1.20:8443/", "0xC0.0xA8.1.20:8443": "https://192.168.1.20:8443/",
                "[FE80:0:0:0::1]:8443": "https://[fe80::1]:8443/"}[typed]
    assert pinned.covers_url(reported)


def _der_b64(pem: str) -> str:
    import base64

    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    return base64.b64encode(x509.load_pem_x509_certificate(pem.encode()).public_bytes(serialization.Encoding.DER)).decode()


def _loaded(pinned_edge, url, success=True):
    pinned_edge.core.NavigationCompleted.handlers[0](SimpleNamespace(Source=url), SimpleNamespace(IsSuccess=success))


def test_windows_holds_a_loaded_page_to_the_key_even_when_windows_trusts_its_certificate(pinned_edge, devtools_answers):
    # WebView2 asks nothing about a certificate Windows trusts: after the page loads, the one it used is read back.
    devtools_answers.answer = json.dumps({"tableNames": [_der_b64(RIGHT[0])]})
    _loaded(pinned_edge, f"{JOINED}/#/overview")
    assert devtools_answers.asked == [("Network.getCertificate", {"origin": JOINED})] and pinned_edge.refused == []
    devtools_answers.answer = json.dumps({"tableNames": [_der_b64(WRONG[0]), _der_b64(RIGHT[0])]})
    _loaded(pinned_edge, f"{JOINED}/")
    assert pinned_edge.refused == [True]


@pytest.mark.parametrize("answer", [None, "", "{}", '{"tableNames": []}', '{"tableNames": ["not base64!"]}', "not json"])
def test_windows_leaves_a_page_whose_certificate_cant_be_read(pinned_edge, devtools_answers, answer):
    devtools_answers.answer = answer
    _loaded(pinned_edge, f"{JOINED}/")
    assert pinned_edge.refused == [True]


def test_windows_reads_back_only_the_joined_servers_pages(pinned_edge, devtools_answers):
    _loaded(pinned_edge, "https://mychart.example.org/")
    _loaded(pinned_edge, f"{JOINED}/", success=False)
    _loaded(pinned_edge, "about:blank")
    assert devtools_answers.asked == [] and pinned_edge.refused == []


def test_windows_with_both_checks_can_open_a_joined_server(pinned_edge):
    assert pinned_edge.keys.ready.is_set() and pinned_edge.keys.available is True
    assert pinned_edge.core.NavigationStarting.handlers == []


def test_windows_notes_certificates_before_the_first_page(pinned_edge):
    # Network.getCertificate answers only from what was noted while a page loaded, and keeps none of the page itself.
    assert pinned_edge.asked_when_ready == [("Network.enable", {"maxTotalBufferSize": 0, "maxResourceBufferSize": 0})]
    assert pinned_edge.ready_order.index("Network.enable") < pinned_edge.ready_order.index("pywebview")


def test_windows_that_cant_note_certificates_wont_go_to_the_joined_server(monkeypatch):
    def broken(core, method, params, done):
        raise RuntimeError("no DevTools protocol")

    monkeypatch.setattr(windows_window, "devtools", broken)
    keys, site = windows_window.KeyChecks(), sites.PinnedServer(JOINED, RIGHT[1])
    cls = type("Edge", (FakeEdge,), {})
    windows_window.guard_edge(cls, SimpleNamespace(CoreWebView2ServerCertificateErrorAction=ACTIONS), lambda url: None,
                              lambda m: None, pinned=lambda: site, keys=keys)
    core = SimpleNamespace(ServerCertificateErrorDetected=Event(), NavigationCompleted=Event(), NavigationStarting=Event())
    cls().on_webview_ready(SimpleNamespace(CoreWebView2=core), SimpleNamespace(IsSuccess=True))
    assert keys.available is False
    going = SimpleNamespace(Uri=f"{JOINED}/", Cancel=False)
    core.NavigationStarting.handlers[0](None, going)
    assert going.Cancel is True


def test_windows_too_old_to_check_keys_wont_go_to_the_joined_server():
    keys, site = windows_window.KeyChecks(), sites.PinnedServer(JOINED, RIGHT[1])
    cls = type("Edge", (FakeEdge,), {})
    windows_window.guard_edge(cls, SimpleNamespace(), lambda url: None, lambda m: None, pinned=lambda: site, keys=keys)
    core = SimpleNamespace(NavigationCompleted=Event(), NavigationStarting=Event())        # no certificate event
    cls().on_webview_ready(SimpleNamespace(CoreWebView2=core), SimpleNamespace(IsSuccess=True))
    assert keys.ready.is_set() and keys.available is False
    going = SimpleNamespace(Uri=f"{JOINED}/api/screens/enter?ticket=x", Cancel=False)
    core.NavigationStarting.handlers[0](None, going)
    elsewhere = SimpleNamespace(Uri="http://localhost:8000/", Cancel=False)
    core.NavigationStarting.handlers[0](None, elsewhere)
    assert going.Cancel is True and elsewhere.Cancel is False


def test_windows_forgets_what_it_kept_for_a_server_it_leaves(devtools_answers):
    from app.core import auth
    from app.store import screens
    cleared, deleted = [], []
    win = windows_window.WindowsWindow(SimpleNamespace(uid="x"), sites.Location(lambda: HOME), lambda: HOME, lambda m: None,
                                       lambda: None)
    win.keys.core = SimpleNamespace(ClearServerCertificateErrorActionsAsync=lambda: cleared.append(True),
                                    CookieManager=SimpleNamespace(DeleteCookies=lambda name, uri: deleted.append((name, uri))))
    win.on_ui = lambda fn: fn()
    win.forget_server("https://3232235796:8443")
    assert cleared == [True]
    assert devtools_answers.asked == [("Storage.clearDataForOrigin", {"origin": JOINED, "storageTypes": "all"})]
    assert deleted == [(screens.COOKIE, f"{JOINED}/"), (auth.SESSION_COOKIE, f"{JOINED}/")]


@pytest.mark.parametrize("place,covered", [
    (("https", "192.168.1.20", 8443), True), (("HTTPS", "192.168.1.20", "8443"), True), (("https", "192.168.1.20", 443), False),
    (("http", "192.168.1.20", 8443), False), (("https", "192.168.1.200", 8443), False), (("https", None, None), False)])
def test_the_pin_covers_the_joined_servers_door_alone(place, covered):
    assert sites.PinnedServer(JOINED, RIGHT[1]).covers(*place) is covered


def test_the_pin_covers_an_ipv6_door_with_or_without_brackets():
    pinned = sites.PinnedServer("https://[fe80::1]:8443", RIGHT[1])
    assert pinned.covers("https", "fe80::1", 8443) and pinned.covers("https", "[FE80::1]", 8443)
    assert pinned.covers_url("https://[fe80::1]:8443/x") and not pinned.covers_url("https://[fe80::2]:8443/x")


def test_the_pin_matches_the_key_not_the_certificate():
    pinned = sites.PinnedServer(JOINED, RIGHT[1])
    assert RENEWED[0] != RIGHT[0] and RENEWED[1] == RIGHT[1]           # renewed over the same key, as the server does
    assert pinned.matches_pem(RIGHT[0]) and pinned.matches_pem(RENEWED[0]) and not pinned.matches_pem(WRONG[0])
    assert not pinned.matches_der(None) and not pinned.matches_der(b"junk") and not pinned.matches_pem(None)


def test_windows_reports_each_address(edge):
    edge.instance.on_source_changed(SimpleNamespace(Source="https://mychart.example.org/"), None)
    assert edge.sources == ["https://mychart.example.org/"] and edge.instance.url == "https://mychart.example.org/"


def test_windows_title_names_the_site_and_comes_back(monkeypatch):
    titles, loaded, bars, changes = [], [], [], []
    window = SimpleNamespace(set_title=titles.append, load_url=loaded.append, uid="x")
    win = windows_window.WindowsWindow(window, sites.Location(lambda: HOME, own_page=True), lambda: HOME, lambda m: None, lambda: changes.append(1))
    monkeypatch.setattr(win, "show_bar", bars.append)
    win.apply("about:blank")                                  # the starting page
    assert titles[-1] == "Syntropy Health" and not win.away and bars[-1] is None and not changes
    win.apply("https://mychart.example.org/login")
    assert titles[-1] == "mychart.example.org - Syntropy Health" and win.away and bars[-1] == "mychart.example.org" and changes == [1]
    win.go_home()
    assert loaded == [f"{HOME}/#/sources"]
    win.apply(f"{HOME}/#/sources")
    assert titles[-1] == "Syntropy Health" and not win.away and bars[-1] is None and changes == [1, 1]


def test_windows_bar_trouble_doesnt_stop_the_title(monkeypatch):
    titles = []
    win = windows_window.WindowsWindow(SimpleNamespace(set_title=titles.append), sites.Location(lambda: HOME), lambda: HOME,
                                       lambda m: None, lambda: None)

    def broken(_name):
        raise OSError("no WinForms here")

    monkeypatch.setattr(win, "show_bar", broken)
    win.apply("https://mychart.example.org/")
    assert titles == ["mychart.example.org - Syntropy Health"]


# ---------------------------------------------------------------------------
# The Mac's sign-in sheet
# ---------------------------------------------------------------------------

HOME_ORIGINS = sites.home_origins(HOME)


@pytest.mark.parametrize("url,goes", [
    ("https://mychart.example.org/oauth2/authorize?state=x", True), ("http://127.0.0.1:9000/authorize", True),
    ("http://localhost:8001/", True), ("https://localhost:8000/", True),
    ("http://localhost:8000/#/sources", False), ("http://127.0.0.1:8000/callback?code=x", False),
    ("about:blank", False), ("blob:https://evil.example/abc", False), ("data:text/html,x", False), ("mailto:a@example.test", False),
    ("vscode://file/etc/hosts", False), ("http://[bad", False), (None, False)])
def test_only_another_web_address_goes_to_the_sheet(url, goes):
    assert sites.belongs_in_sheet(url, HOME_ORIGINS) is goes


def test_with_no_home_known_nothing_goes_to_the_sheet():
    assert sites.belongs_in_sheet("https://mychart.example.org/", set()) is False


@pytest.mark.parametrize("url,may", [
    ("https://mychart.example.org/", "load"), ("http://127.0.0.1:9000/", "load"), ("HTTPS://MyChart.example.org/", "load"),
    ("about:blank", "load"), ("blob:https://mychart.example.org/abc", "load"), ("data:text/html,x", "load"),
    ("mailto:a@example.test", "leave"),
    ("ssh://evil.example/", "refuse"), ("smb://evil.example/share", "refuse"), ("vscode://file/etc/hosts", "refuse"), ("file:///etc/passwd", "refuse"),
    ("x-apple.systempreferences:com.apple.preference.security", "refuse"), ("epic://sign-in", "refuse"), ("tel:5551234", "refuse"), ("", "refuse"), (None, "refuse")])
def test_what_a_page_in_the_sheet_may_do(url, may):
    assert sites.sheet_may(url) == may


@pytest.mark.parametrize("url,ended", [
    ("http://localhost:8000/#/sources?connected=abc", "#/sources?connected=abc"),
    ("http://127.0.0.1:8000/#/sources?problem=a%2Fb", "#/sources?problem=a%2Fb"),
    ("http://localhost:8000/", ""), ("http://localhost:8000", ""),
    # Still going: the callback, the page that asks, and the relay's hand-off in the address.
    ("http://localhost:8000/callback?code=x&state=y", None), ("http://localhost:8000/callback/choose?state=y", None),
    ("http://localhost:8000/callback#access_token=t&state=s", None),
    # Only this server's own pages end a sign-in, whatever the address says after the #.
    ("https://evil.example/#/settings", None), ("http://localhost:8001/#/settings", None), ("https://localhost:8000/#/settings", None),
    ("https://mychart.example.org/", None), ("blob:http://localhost:8000/#/settings", None), ("about:blank#/settings", None), (None, None)])
def test_where_a_sign_in_ended(url, ended):
    assert sites.sign_in_ended(url, HOME_ORIGINS) == ended


def test_the_address_a_sign_in_ends_on_stays_text_in_the_page():
    # It's put in the page with json.dumps: whatever the address held stays a string.
    route = sites.sign_in_ended("http://localhost:8000/#/x';alert(1)//", HOME_ORIGINS)
    assert json.loads(json.dumps(route)) == route and route.startswith("#/")


@pytest.mark.parametrize("url,shows", [("http://localhost:8000/callback/choose?state=y", True), ("http://localhost:8000/callback", False),
                                       ("http://localhost:8000/callback#access_token=t&state=s", False), ("http://localhost:8000/other", True)])
def test_which_of_the_servers_own_pages_are_read(url, shows):
    assert sites.sign_in_page_shows(url) is shows


@pytest.mark.parametrize("url,name,lock", [
    ("https://MyChart.example.org/login", "mychart.example.org", "lock"), ("http://clinic.example.org/", "clinic.example.org", "open"),
    ("http://localhost:8000/callback", "Syntropy Health", ""), ("http://127.0.0.1:8000/callback/choose", "Syntropy Health", ""),
    ("http://localhost:8001/", "localhost", "open"), ("https://localhost:8000/", "localhost", "lock"),
    ("blob:https://evil.example/abc", "evil.example", ""), ("about:blank", "A page with no address", ""), ("data:text/html,x", "A page with no address", "")])
def test_the_sheets_bar_names_the_site(url, name, lock):
    assert sites.sheet_bar(url, HOME_ORIGINS) == (name, lock)
