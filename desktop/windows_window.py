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
  key this computer paired with (sites.PinnedServer), and the request is cancelled when it shows any other. Every other
  site's certificate error is left to WebView2, which refuses it.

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
               pinned: Optional[Callable[[], Optional[sites.PinnedServer]]] = None) -> None:
    """Replaces what pywebview subscribes to WebView2's events. It looks each handler up when the view is ready, so this
    has to run before webview.start. ``module`` is webview.platforms.edgechromium. ``pinned`` says which household
    server this computer joined, and its key."""
    module.js_bridge_call = sites.drop_bridge_call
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
        if args.IsSuccess:
            # Before pywebview's own handler, which starts loading the first page.
            try:
                sender.CoreWebView2.ServerCertificateErrorDetected += check_certificate
            except AttributeError:      # a runtime too old to have it: a joined server's page then can't open at all
                log.warning("This WebView2 runtime can't check a joined server's key; update WebView2 to open one")
        real_ready(self, sender, args)
        if args.IsSuccess:
            try:
                sender.CoreWebView2.LaunchingExternalUriScheme += refuse_external_scheme
            except AttributeError:      # an older WebView2 runtime asks the person itself
                log.info("This WebView2 runtime has no external scheme event")
        elif on_view_failed:
            threading.Thread(target=on_view_failed, args=(_text(args.InitializationException),), daemon=True).start()

    edge_class.on_new_window_request = on_new_window_request
    edge_class.on_source_changed = on_source_changed
    edge_class.on_script_notify = on_script_notify
    edge_class.on_webview_ready = on_webview_ready


def refuse_external_scheme(_sender: Any, args: Any) -> None:
    args.Cancel = True
    log.warning("Refused a page's attempt to start another program")


def certificate_checker(module: Any, pinned: Optional[Callable[[], Optional[sites.PinnedServer]]]) -> Callable[[Any, Any], None]:
    """WebView2's ServerCertificateErrorDetected, for a certificate nothing vouches for. The joined server's door is let
    through for its pinned key alone; any other site's error is left as it is (WebView2 refuses it).

    AlwaysAllow is the only way WebView2 offers to go ahead, and it remembers the choice for the rest of the session.
    Tried on Windows (GitHub's windows-latest, 2026-11-25, with the same handler): the pinned key loads its page, script
    and fetch; a wrong key is refused; and after the key was allowed at an address, a different key there got no request
    at all. Two things WebView2 then does fail closed, not open: it raised no event for the swapped key (the page just
    doesn't load, so the "key changed" page comes from the app's own pinned request, not from here), and it remembers a
    refusal for the session, so after pairing again with a server whose key changed at the same address, the window may
    need the app reopened."""

    def check(_sender: Any, args: Any) -> None:
        site = None
        try:
            site = pinned() if pinned else None
            if site is None or not site.covers_url(_text(args.RequestUri)):
                return
            actions = module.CoreWebView2ServerCertificateErrorAction
            allow = site.matches_pem(_text(args.ServerCertificate.ToPemEncoding()))
            args.Action = actions.AlwaysAllow if allow else actions.Cancel
        except Exception:  # noqa: BLE001 - not allowed, then: WebView2's own answer refuses it
            log.exception("Couldn't check a server's certificate")
            return
        if not allow:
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
                   self.pinned)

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
