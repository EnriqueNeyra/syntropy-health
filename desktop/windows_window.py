"""
The Windows window's dealings with web pages, where pywebview's defaults would let a page do too much and leave a
person stranded on a sign-in page:

- The title bar names any other site, and a bar with a back button appears under it (the tray menu offers the same).
  pywebview turns off the browser's keys and menus outside debugging, so nothing else in the window can go back.
- A page can't start another program: the WebView2 event for external schemes is refused, and a link only leaves the
  window when a person clicked it (sites.py).
- pywebview's bridge, which any page can reach, is dropped. Only pages the app writes itself are listened to. (Joining
  a household server goes through this computer's own server instead: see app/api/desktop.py.)
- A household server this computer joined is reached at its network door, HTTPS with a key nothing vouches for, which
  WebView2 reports as a certificate error. For that address alone, the error is passed over when the server shows the
  key this computer paired with (sites.PinnedServer), and the request is cancelled otherwise, whatever goes wrong while
  deciding. Every other site's certificate error is left to WebView2, which refuses it.
- WebView2 only asks about a certificate Windows itself distrusts. One that Windows trusts for that name (a company's or
  an antivirus program's inspection certificate, or one issued by mistake) is never asked about. So once a page of the
  joined server has loaded, the certificate WebView2 used for it is read back (the DevTools protocol's
  Network.getCertificate) and held to the pin; if it isn't the pinned key, or can't be read, the window leaves at once
  for the app's own "that isn't the server" page. What that leaves: on Windows, the first request to such a server goes
  out before the check, and that request is the window's one-time ticket (GET /api/screens/enter): someone holding a
  certificate Windows trusts for the address could use it, within its minute, to get that window's cookie for the real
  server. It's the door's cookie only: the person's password is still needed past the sign-in page, and the app's token,
  which the app only ever sends to the pinned key, isn't exposed. A Mac checks every connection before it's used.
- A runtime too old to report certificate errors at all can't hold a server to its key: the app then doesn't open a
  joined server (it says WebView2 needs updating), and the window refuses to go there.

Written against pywebview's EdgeChrome class, given as an argument so the rules can be tested without Windows.
"""

from __future__ import annotations

import json
import logging
import threading
from typing import Any, Callable, Optional

import sites

log = logging.getLogger("syntropy.desktop")

APP_NAME = "Syntropy Health"


def _text(value: Any) -> str:
    return str(value) if value is not None else ""


def guard_edge(edge_class: Any, module: Any, on_source: Callable[[str], None],
               on_own_message: Callable[[dict[str, Any]], None],
               on_view_failed: Optional[Callable[[str], None]] = None,
               pinned: Optional[Callable[[], Optional[sites.PinnedServer]]] = None,
               keys: Optional["KeyChecks"] = None) -> None:
    """Replaces what pywebview subscribes to WebView2's events. It looks each handler up when the view is ready, so this
    has to run before webview.start. ``module`` is webview.platforms.edgechromium. ``pinned`` says which household
    server this computer joined, and its key; ``keys`` hears whether this runtime can hold it to that key."""
    module.js_bridge_call = sites.drop_bridge_call
    keys = keys if keys is not None else KeyChecks()
    real_ready, real_source, real_notify = edge_class.on_webview_ready, edge_class.on_source_changed, edge_class.on_script_notify
    check_certificate = certificate_checker(module, pinned)

    def on_new_window_request(_self: Any, _sender: Any, args: Any) -> None:
        args.set_Handled(True)
        url = _text(args.get_Uri())
        # Set by WebView2 only for a real click. A page's own a.click() or window.open() doesn't count.
        if getattr(args, "IsUserInitiated", True) is False:
            log.warning("Refused a link opened by a page without a click")
            return
        import webbrowser
        webbrowser.open(url)

    def on_source_changed(self: Any, sender: Any, args: Any) -> None:
        real_source(self, sender, args)
        on_source(_text(sender.Source))

    def on_script_notify(self: Any, sender: Any, args: Any) -> None:
        try:
            body = json.loads(_text(args.get_WebMessageAsJson()))
        except ValueError:
            return
        if isinstance(body, list) and body and body[0] == "_pywebviewAlert":      # alert() on a sign-in page
            real_notify(self, sender, args)
        elif isinstance(body, str):
            try:
                message = json.loads(body)
            except ValueError:
                return
            if isinstance(message, dict) and sites.is_own_page_token(message.pop("token", None)):
                message["_own_page"] = True
                threading.Thread(target=on_own_message, args=(message,), daemon=True).start()

    def on_webview_ready(self: Any, sender: Any, args: Any) -> None:
        try:
            if args.IsSuccess:
                core = sender.CoreWebView2
                keys.core = core
                # Before pywebview's own handler, which starts loading the first page.
                keys.available = _subscribe(core, "ServerCertificateErrorDetected", check_certificate)
                keys.available = _subscribe(core, "NavigationCompleted", check_used_certificate) and keys.available
                keys.available = keys.available and record_certificates(core)
                if not keys.available:
                    log.warning("This WebView2 runtime can't hold a joined server to its key; update WebView2 to open one")
                    _subscribe(core, "NavigationStarting", refuse_joined)
            real_ready(self, sender, args)
            if args.IsSuccess:
                if not _subscribe(sender.CoreWebView2, "LaunchingExternalUriScheme", refuse_external_scheme):
                    log.info("This WebView2 runtime has no external scheme event")      # it asks the person itself
            elif on_view_failed:
                threading.Thread(target=on_view_failed, args=(_text(args.InitializationException),), daemon=True).start()
        finally:
            keys.ready.set()

    def check_used_certificate(sender: Any, args: Any) -> None:
        """A page of the joined server has loaded: was it over the pinned key? (See the module's docstring.)"""
        try:
            site = pinned() if pinned else None
            if site is None or not args.IsSuccess or not site.covers_url(_text(sender.Source)):
                return
        except Exception:  # noqa: BLE001
            log.exception("Couldn't tell whether a page came from the joined server")
            return
        scheme, host, port = site.origin
        origin_text = f"{scheme}://{sites.url_host(host)}" + ("" if port == 443 else f":{port}")

        def answered(text: Optional[str]) -> None:
            if not used_certificate_matches(site, text):
                log.warning("The joined server's page came over a certificate that isn't its pinned key: leaving it")
                site.refused()

        try:
            devtools(sender, "Network.getCertificate", json.dumps({"origin": origin_text}), answered)
        except Exception:  # noqa: BLE001 - can't be read: as good as the wrong one
            log.exception("Couldn't ask WebView2 which certificate it used")
            site.refused()

    def refuse_joined(_sender: Any, args: Any) -> None:
        """Only when the runtime can't check keys: the window doesn't go to the joined server at all."""
        try:
            site = pinned() if pinned else None
            if site is not None and site.covers_url(_text(args.Uri)):
                args.Cancel = True
                log.warning("Refused to open the joined server: this WebView2 runtime can't check its key")
        except Exception:  # noqa: BLE001
            log.exception("Couldn't check a navigation")
            args.Cancel = True

    edge_class.on_new_window_request = on_new_window_request
    edge_class.on_source_changed = on_source_changed
    edge_class.on_script_notify = on_script_notify
    edge_class.on_webview_ready = on_webview_ready


def refuse_external_scheme(_sender: Any, args: Any) -> None:
    args.Cancel = True
    log.warning("Refused a page's attempt to start another program")


class KeyChecks:
    """What this WebView2 can do to hold a joined server to its key: ``ready`` is set once the view has started, and
    ``available`` says whether both of its checks could be set up then. ``core`` is its CoreWebView2."""

    def __init__(self) -> None:
        self.ready = threading.Event()
        self.available = False
        self.core: Any = None


def _subscribe(core: Any, event: str, handler: Callable[[Any, Any], None]) -> bool:
    try:
        target = getattr(core, event)
        target += handler
        setattr(core, event, target)
        return True
    except Exception:  # noqa: BLE001 - a runtime without it
        return False


def devtools(core: Any, method: str, params: str, done: Callable[[Optional[str]], None]) -> None:
    """CoreWebView2.CallDevToolsProtocolMethodAsync, on the window's thread; ``done`` gets the answer's JSON text, or None
    if there wasn't one, on a thread of its own."""
    from System import Action, String
    from System.Threading.Tasks import Task

    def finished(task: Any) -> None:
        try:
            text = None if task.IsFaulted or task.IsCanceled else str(task.Result)
        except Exception:  # noqa: BLE001
            text = None
        threading.Thread(target=done, args=(text,), daemon=True).start()

    core.CallDevToolsProtocolMethodAsync(method, params).ContinueWith(Action[Task[String]](finished))


def record_certificates(core: Any) -> bool:
    """Has WebView2 note the certificate each response came over, which is what Network.getCertificate answers from: it
    knows nothing about a page that loaded before this (seen on Windows, GitHub's windows-latest, 2026-12-01: the pinned
    key's own page was read back as having no certificate, and left). Asked once, before the first page: the setting
    stays with the view across pages. The buffer sizes are how much of each response's body is kept beside it: none."""
    def answered(text: Optional[str]) -> None:
        if text is None:
            log.warning("WebView2 won't note which certificate a page came over, so a joined server's pages will be left")

    try:
        devtools(core, "Network.enable", json.dumps({"maxTotalBufferSize": 0, "maxResourceBufferSize": 0}), answered)
        return True
    except Exception:  # noqa: BLE001 - without it no page of a joined server can be checked
        log.exception("Couldn't ask WebView2 to note which certificate a page came over")
        return False


def used_certificate_matches(site: sites.PinnedServer, answer: Optional[str]) -> bool:
    """Network.getCertificate's answer ({"tableNames": [leaf, ...]}, each base64 DER): the leaf holds the pinned key.
    Anything else, including no answer, is no."""
    import base64
    try:
        chain = json.loads(answer or "").get("tableNames")
        return bool(chain) and site.matches_der(base64.b64decode(chain[0]))
    except Exception:  # noqa: BLE001
        return False


def certificate_checker(module: Any, pinned: Optional[Callable[[], Optional[sites.PinnedServer]]]) -> Callable[[Any, Any], None]:
    """WebView2's ServerCertificateErrorDetected, for a certificate Windows distrusts. The joined server's door is let
    through for its pinned key alone; any other site's error is left as it is (WebView2 refuses it). Once a request is
    known to be for the joined server, every outcome but its pinned key is Cancel: WebView2's own answer there (Default)
    would be its warning page, not a refusal. If which server is joined can't be told, it's Cancel too.

    AlwaysAllow is the only way WebView2 offers to go ahead, and it remembers the choice for the rest of the session
    (ClearServerCertificateErrorActionsAsync forgets it: WindowsWindow.forget_server). Seen on Windows (GitHub's
    windows-latest, 2026-11-25, with a copy of an earlier version of this handler, before the canonical address and
    fail-closed changes): the pinned key loaded its page, script and fetch; a wrong key was refused; after the key was
    allowed at an address, a different key there got no request at all, and WebView2 raised no event for it (the page
    just didn't load), so the "key changed" page then comes from the app's own pinned request; and a refusal was
    remembered for the session too. scripts/check_windows_pin.py now runs these against this code itself, in the
    windows CI job; until that has run, this version is untried on Windows."""

    def cancel(args: Any) -> None:
        try:
            args.Action = module.CoreWebView2ServerCertificateErrorAction.Cancel
        except Exception:  # noqa: BLE001
            log.exception("Couldn't refuse a certificate")

    def check(_sender: Any, args: Any) -> None:
        try:
            site = pinned() if pinned else None
        except Exception:  # noqa: BLE001 - which server is joined can't be told: refuse
            log.exception("Couldn't tell which server is joined")
            return cancel(args)
        if site is None:
            return
        try:
            joined = site.covers_url(_text(args.RequestUri))
        except Exception:  # noqa: BLE001 - which address this is can't be told: refuse
            log.exception("Couldn't read a certificate error's address")
            return cancel(args)
        if not joined:
            return
        allow = False
        try:
            allow = site.matches_pem(_text(args.ServerCertificate.ToPemEncoding()))
        except Exception:  # noqa: BLE001
            log.exception("Couldn't read the joined server's certificate")
        if allow:
            try:
                args.Action = module.CoreWebView2ServerCertificateErrorAction.AlwaysAllow
                return
            except Exception:  # noqa: BLE001
                log.exception("Couldn't let the joined server through")
        cancel(args)
        site.refused()

    return check


class WindowsWindow:
    def __init__(self, window: Any, location: sites.Location, home_url: Callable[[], str],
                 on_request: Callable[[dict[str, Any]], None], on_away_changed: Callable[[], None],
                 on_view_failed: Optional[Callable[[str], None]] = None,
                 pinned: Optional[Callable[[], Optional[sites.PinnedServer]]] = None):
        self.window = window
        self.location = location
        self.home_url = home_url
        self.on_request = on_request
        self.on_away_changed = on_away_changed
        self.on_view_failed = on_view_failed
        self.pinned = pinned
        self.keys = KeyChecks()
        self.away = False
        self.bar: Any = None
        self.bar_label: Any = None
        self.home_colour: Any = None
        self.lock = threading.Lock()

    def guard(self) -> None:
        import webview.platforms.winforms  # noqa: F401 - loads what EdgeChrome needs, in pywebview's own order
        from webview.platforms import edgechromium

        edgechromium.webbrowser = sites.only_when_clicked(lambda: True)     # on_new_window_request has already asked
        guard_edge(edgechromium.EdgeChrome, edgechromium, self.source_changed, self.on_request, self.on_view_failed,
                   self.pinned, self.keys)

    def checks_keys(self, timeout: float = 30) -> bool:
        """Whether this window can hold a joined server to its key, once its web view has started."""
        return self.keys.ready.wait(timeout) and self.keys.available

    def forget_server(self, url: str) -> None:
        """Leaving a server, or pairing again: what WebView2 remembers about it goes. Its choices about certificates for
        the session, everything kept for that origin, and its cookies. Best effort, on the window's thread."""
        core = self.keys.core
        here = sites.origin(url)
        if core is None or here is None:
            return
        from app.core import auth
        from app.store import screens
        origin_text = f"https://{sites.url_host(here[1])}" + ("" if here[2] == 443 else f":{here[2]}")

        def clear() -> None:
            for what, step in (
                    ("certificate choices", lambda: core.ClearServerCertificateErrorActionsAsync()),
                    ("its data", lambda: devtools(core, "Storage.clearDataForOrigin",
                                                  json.dumps({"origin": origin_text, "storageTypes": "all"}), lambda _t: None)),
                    ("its cookies", lambda: [core.CookieManager.DeleteCookies(name, origin_text + "/")
                                             for name in (screens.COOKIE, auth.SESSION_COOKIE)])):
                try:
                    step()
                except Exception:  # noqa: BLE001 - the rest still goes
                    log.exception("Couldn't forget %s for %s", what, origin_text)

        self.on_ui(clear)

    def on_ui(self, fn: Callable[[], None]) -> None:
        from webview.platforms.winforms import BrowserView

        form = BrowserView.instances.get(self.window.uid)
        if form is None:
            return
        from System import Func, Type

        def run() -> Any:
            fn()
            return None

        form.Invoke(Func[Type](run))

    def source_changed(self, url: str) -> None:
        # On WebView2's thread, which set_title has to wait for.
        threading.Thread(target=self.apply, args=(url,), daemon=True).start()

    def apply(self, url: str) -> None:
        with self.lock:
            away = self.location.is_away(url)
            changed = away != self.away
            self.away = away
            name: Optional[str] = sites.site_name(url) if away else None
            self.window.set_title(f"{name} - {APP_NAME}" if name else APP_NAME)
            try:
                self.show_bar(name)
            except Exception:  # noqa: BLE001 - the title and the tray menu still say where you are and go back
                log.exception("Couldn't show the back bar")
        if changed:
            self.on_away_changed()

    def go_home(self) -> None:
        self.window.load_url(f"{self.home_url().rstrip('/')}/#/sources")

    def show_bar(self, name: Optional[str]) -> None:
        from webview.platforms.winforms import BrowserView

        form = BrowserView.instances.get(self.window.uid)
        if form is None:
            return

        def update() -> Any:
            if self.bar is None:
                self.build_bar(form)
            self.bar_label.Text = f"You're on {name}" if name else ""
            self.bar.Visible = bool(name)
            self.paint_behind(form, bool(name))

        from System import Func, Type
        form.Invoke(Func[Type](update))

    def paint_behind(self, form: Any, away: bool) -> None:
        """A site with no background of its own expects white, not the dark this window opened with in dark mode."""
        try:
            from System.Drawing import Color

            view = form.browser.webview
            if self.home_colour is None:
                self.home_colour = view.DefaultBackgroundColor
            view.DefaultBackgroundColor = Color.White if away else self.home_colour
        except Exception:  # noqa: BLE001 - only the colour behind a page
            log.exception("Couldn't set the colour behind the page")

    def build_bar(self, form: Any) -> None:
        import System.Windows.Forms as WinForms

        bar = WinForms.ToolStrip()
        bar.Dock = WinForms.DockStyle.Top
        bar.GripStyle = WinForms.ToolStripGripStyle.Hidden
        back = WinForms.ToolStripButton(f"‹ Back to {APP_NAME}")
        back.Click += lambda *_: threading.Thread(target=self.go_home, daemon=True).start()
        label = WinForms.ToolStripLabel("")
        label.Alignment = WinForms.ToolStripItemAlignment.Right
        bar.Items.Add(back)
        bar.Items.Add(label)
        bar.Visible = False
        # Added last, so it's docked first, and the web view fills what's left.
        form.Controls.Add(bar)
        self.bar, self.bar_label = bar, label
