"""
The Mac window: Syntropy Health's interface drawn edge to edge in a native window, the way Mac apps look and behave.

- The title bar is transparent and the sidebar shows the system's sidebar material, with the window buttons in it, as in
  Mail or Notes. The page leaves room for them and says where the window can be dragged (html[data-shell=mac] in
  app.css, and desktopBridge in app.js).
- A full menu bar with the usual shortcuts: Settings (⌘,), New Chat (⌘N), Find (⌘F), the sections (⌘1–⌘9), Back and
  Forward (⌘[ ⌘]), Reload (⌘R) and text size (⌘+ ⌘− ⌘0). Right-clicking the Dock icon offers the menu bar item's choices.
- The window remembers its size and place.
- The app is in the Dock (and ⌘-Tab) only while its window is open. Closed, it runs on in the menu bar alone, like
  other menu bar apps; opening the window from there puts it back in the Dock.
- A page going to another site (a health system's sign-in) opens it in a sheet instead (mac_sign_in.py), and the window
  stays on Syntropy Health.
- Should another site still end up in the window (the window wasn't on screen to attach a sheet to, say), it gets an
  ordinary title bar naming the site, with a "‹ Syntropy Health" back button beside the window buttons (a navigational
  toolbar item, like Safari's) that returns to the app: those pages don't leave room for the window buttons or offer a
  way back. The window keeps its size and place through the change.

The page talks to the window through a WebKit message handler, "syntropyDesktop": which theme it shows (so the sidebar
material and title bar match it), its title (for the Window menu and Mission Control), when it's ready to be seen, and
when the top of the window is dragged. Only the main frame of Syntropy Health's own pages is listened to (sites.py says
which those are); another site in the window, or a frame in one, can't rename it or move it. pywebview's own JavaScript
bridge can't be used (it builds functions with new Function(), which the page's Content-Security-Policy forbids), and it
would answer any site, so its calls are dropped. The window runs scripts in the page with evaluateJavaScript, which that
policy doesn't restrict.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable, Optional

import AppKit
import Foundation
import mac_trust
import objc
import sites
import WebKit
from Foundation import (NSURL, NSDownloadsDirectory, NSObject, NSSearchPathForDirectoriesInDomains, NSURLErrorCancelled,
                        NSURLErrorDomain, NSUserDomainMask)
from mac_sign_in import NOT_FAILURES, SignInSheet, url_text as _url_text
from PyObjCTools import AppHelper
from webview.platforms import cocoa
from webview.platforms.cocoa import BrowserView

log = logging.getLogger("syntropy.desktop")

HANDLER = "syntropyDesktop"
HELP_URL = "https://health.syntropylabs.io/docs/"
# (title, route) for ⌘1 onwards, in the sidebar's order.
SECTIONS = [("Overview", "overview"), ("Ask", "ask"), ("Trends", "trends"), ("Scans", "scans"), ("Workouts", "workouts"),
            ("Journal", "journal"), ("Timeline", "timeline"), ("Records", "records"), ("Sources", "sources")]
# Find… goes to the search of the page that's open, or to the one at the top where a page has none.
FIND = ("[...document.querySelectorAll('.content input[type=search]'), document.querySelector('#top-search input')]"
        ".find((el) => el?.offsetParent)?.focus()")
ZOOM_STEPS = [0.75, 0.85, 0.9, 1.0, 1.1, 1.2, 1.35, 1.5]
BACK_ITEM = "syntropy.back"          # the toolbar's "‹ Syntropy Health" button, shown on other sites
ASKED_TWICE = 1.0                    # seconds in which asking for the same file again is a double-click
CLICK_COUNTS_FOR = 1.5               # seconds a person's click or key press lets a link leave the window
AEVT, QUIT = int.from_bytes(b"aevt", "big"), int.from_bytes(b"quit", "big")     # the Apple event that asks an app to quit

WKScriptMessageHandler = objc.protocolNamed("WKScriptMessageHandler")
NSToolbarDelegate = objc.protocolNamed("NSToolbarDelegate")


class _Bridge(NSObject, protocols=[WKScriptMessageHandler]):
    """Receives the page's messages (on the main thread)."""

    def initWithCallback_(self, callback):
        self = objc.super(_Bridge, self).init()
        if self is not None:
            self.callback = callback
        return self

    def userContentController_didReceiveScriptMessage_(self, _controller, message):
        try:
            data = json.loads(str(message.body()))       # the page sends JSON text
            if isinstance(data, dict):
                # Where the message came from: some requests are only taken from this Mac's own server.
                frame = message.frameInfo()
                origin = frame.securityOrigin()
                data["_origin"] = f"{origin.protocol()}://{origin.host()}:{origin.port()}"
                data["_from"] = _origin(origin.protocol(), origin.host(), origin.port())
                data["_main_frame"] = bool(frame.isMainFrame())
                data["_own_page"] = sites.is_own_page_token(data.pop("token", None))
                self.callback(data)
        except Exception:  # noqa: BLE001 - a bad message must never take the app down
            log.exception("Couldn't handle a message from the page")


class _MenuTarget(NSObject):
    def initWithActions_(self, actions):
        self = objc.super(_MenuTarget, self).init()
        if self is not None:
            self.actions = actions
        return self

    def perform_(self, sender):
        # Menu items carry their action as the represented object, buttons as their identifier. (A button answers
        # representedObject too, with nothing, so ask what the sender is rather than what it responds to.)
        key = sender.representedObject() if sender.isKindOfClass_(AppKit.NSMenuItem) else sender.identifier()
        action = self.actions.get(str(key))
        if action:
            action()

    def validateMenuItem_(self, item):
        # Asked as a menu opens: items that don't apply now are left out (Open in Browser, while joined to a server).
        hide = getattr(self, "hide_when", {}).get(str(item.representedObject()))
        if hide is not None:
            item.setHidden_(bool(hide()))
        return True

    def quitAsked_withReply_(self, _event, _reply):
        self.actions["quit"]()


class _ToolbarDelegate(NSObject, protocols=[NSToolbarDelegate]):
    """Makes the toolbar's one optional item, the back button shown on other sites."""

    def initWithMaker_(self, make):
        self = objc.super(_ToolbarDelegate, self).init()
        if self is not None:
            self.make = make
        return self

    def toolbarAllowedItemIdentifiers_(self, _toolbar):
        return [BACK_ITEM]

    def toolbarDefaultItemIdentifiers_(self, _toolbar):
        return []

    def toolbar_itemForItemIdentifier_willBeInsertedIntoToolbar_(self, _toolbar, identifier, _inserted):
        return self.make() if identifier == BACK_ITEM else None


class _URLObserver(NSObject):
    """Tells the window each time the web view's address changes (key-value observing of WKWebView.URL)."""

    def initWithCallback_(self, callback):
        self = objc.super(_URLObserver, self).init()
        if self is not None:
            self.callback = callback
        return self

    def observeValueForKeyPath_ofObject_change_context_(self, _path, _obj, _change, _context):
        try:
            self.callback()
        except Exception:  # noqa: BLE001
            log.exception("Couldn't follow the window's address")


def _origin(scheme: Any, host: Any, port: Any) -> tuple[str, str, int]:
    scheme = str(scheme or "").lower()
    port = int(port or 0) or {"http": 80, "https": 443}.get(scheme, 0)
    return scheme, str(host or "").lower(), port


class _Download(NSObject):
    """A file the page downloads. WebKit refuses a destination that already exists, and pywebview's delegate passes on
    the save panel's choice as it is, so choosing Replace silently kept the old file. This one downloads next to the
    choice and replaces it only once the download is complete, then says how it went."""

    def download_decideDestinationUsingResponse_suggestedFilename_completionHandler_(self, _download, _response, name, handler):
        panel = AppKit.NSSavePanel.savePanel()
        folder = NSSearchPathForDirectoriesInDomains(NSDownloadsDirectory, NSUserDomainMask, True)[0]
        panel.setDirectoryURL_(NSURL.fileURLWithPath_(folder))
        panel.setNameFieldStringValue_(name)
        if panel.runModal() != AppKit.NSFileHandlingPanelOKButton:
            handler(None)
            return
        self.dest = Path(str(panel.filename()))
        self.part = self.dest.with_name(f".{self.dest.name}.part-{secrets.token_hex(4)}")
        handler(NSURL.fileURLWithPath_(str(self.part)))

    def downloadDidFinish_(self, _download):
        try:
            os.replace(self.part, self.dest)
        except OSError as exc:
            log.exception("Couldn't save a download to %s", self.dest)
            self._part_gone()
            _report_download(False, self.dest.name, str(exc))
        else:
            _report_download(True, self.dest.name, "")

    def download_didFailWithError_resumeData_(self, _download, error, _resume):
        self._part_gone()
        # Pressing Cancel in the save panel ends here too, and so does quitting mid-download: neither is news to anyone.
        if error.domain() == NSURLErrorDomain and error.code() == NSURLErrorCancelled:
            log.info("A download was cancelled")
            return
        log.warning("A download failed: %s", error)
        _report_download(False, getattr(self, "dest", Path("the file")).name, str(error.localizedDescription()))

    def _part_gone(self):
        part = getattr(self, "part", None)
        if part:
            part.unlink(missing_ok=True)


class _PageDelegate(BrowserView.BrowserDelegate):
    """pywebview's WebKit delegate, with six differences."""

    def webView_didReceiveAuthenticationChallenge_completionHandler_(self, _webview, challenge, handler):
        # The joined server's door is trusted for its pinned key alone; everything else as the system decides.
        mac_trust.answer(challenge, handler, _current.pinned_server if _current else None)

    def webView_decidePolicyForNavigationAction_decisionHandler_(self, webview, action, handler):
        # Another site opens in the sign-in sheet, and the window stays where it is.
        if _current and (_current.open_in_sheet(action) or _current.asked_twice(action)):
            handler(WebKit.WKNavigationActionPolicyCancel)
        else:
            objc.super(_PageDelegate, self).webView_decidePolicyForNavigationAction_decisionHandler_(webview, action, handler)

    def webView_decidePolicyForNavigationResponse_decisionHandler_(self, webview, response, handler):
        # A link to a file the window can't show. pywebview fetches those again outside the web view, without the
        # sign-in cookie, and would save the refusal as if it were the file.
        if response.canShowMIMEType():
            objc.super(_PageDelegate, self).webView_decidePolicyForNavigationResponse_decisionHandler_(webview, response, handler)
        else:
            handler(WebKit.WKNavigationResponsePolicyDownload)

    def webView_navigationResponse_didBecomeDownload_(self, _webview, _response, download):
        download.setDelegate_(_Download.alloc().init().retain())

    def webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(self, webview, params, frame, handler):
        # A folder chooser (Scans' "A folder or a disc"): pywebview's panel chooses files only. WebKit lists the folder's
        # files for the page, each with its path inside it, as a browser does.
        if not params.allowsDirectories():
            return objc.super(_PageDelegate, self).webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(
                webview, params, frame, handler)
        panel = AppKit.NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(False)
        panel.setCanChooseDirectories_(True)
        panel.setAllowsMultipleSelection_(False)
        handler(panel.URLs() if panel.runModal() == AppKit.NSModalResponseOK else None)

    def webView_didFailProvisionalNavigation_withError_(self, _webview, _navigation, error):
        _report_load_failure(error)

    def webView_didFailNavigation_withError_(self, _webview, _navigation, error):
        _report_load_failure(error)


_current: Optional["MacWindow"] = None      # the window these delegates, made by WebKit and pywebview, report to


def _report_download(ok: bool, name: str, reason: str) -> None:
    if _current:
        _current.download_finished(ok, name, reason)


def _report_load_failure(error: Any) -> None:
    if _current and error.code() not in NOT_FAILURES:
        url = error.userInfo().get("NSErrorFailingURLStringKey") or error.userInfo().get("NSErrorFailingURLKey") or ""
        log.warning("A page didn't load (%s): %s", error.code(), error.localizedDescription())
        if _current.on_load_failed:     # beside the main thread: what it does waits on the main thread
            threading.Thread(target=_current.on_load_failed, daemon=True,
                             args=(str(url), int(error.code()), str(error.localizedDescription()))).start()


def _set_in_dock(on: bool) -> None:
    # A "regular" app has a Dock icon, a menu bar and a place in ⌘-Tab; an "accessory" one has none of them, but its
    # menu bar item and windows keep working.
    app = AppKit.NSApplication.sharedApplication()
    policy = AppKit.NSApplicationActivationPolicyRegular if on else AppKit.NSApplicationActivationPolicyAccessory
    if app.activationPolicy() != policy:
        app.setActivationPolicy_(policy)


class MacWindow:
    """Dresses pywebview's window. Everything here runs on the main thread."""

    def __init__(self, window: Any, *, background: bool, prefs: Any, tray_actions: dict[str, Callable[[], None]],
                 dock_menu_state: Callable[[], dict[str, Any]],
                 on_request: Optional[Callable[[dict[str, Any]], None]] = None,
                 home_url: Optional[Callable[[], str]] = None,
                 on_uninstall: Optional[Callable[[bool], None]] = None,
                 location: Optional[sites.Location] = None,
                 on_load_failed: Optional[Callable[[str, int, str], None]] = None,
                 on_download: Optional[Callable[[bool, str, str], None]] = None,
                 on_away_changed: Optional[Callable[[], None]] = None,
                 pinned: Optional[Callable[[], Optional[sites.PinnedServer]]] = None):
        self.window = window                   # the pywebview Window
        self.background = background
        self.prefs = prefs
        self.tray_actions = tray_actions
        self.dock_menu_state = dock_menu_state
        self.on_request = on_request           # what the app itself acts on (joining a server...)
        self.on_uninstall = on_uninstall       # given whether to delete the data too, once the person has confirmed
        self.ns_window = None
        self.webview = None
        self.shown = False
        self.zoom = prefs.number("zoom", 1.0, ZOOM_STEPS[0], ZOOM_STEPS[-1])
        self.home_url = home_url                            # Syntropy Health's own pages (this Mac's or a joined server)
        self.location = location or sites.Location(home_url or (lambda: None))
        self.away = False                                   # showing another site
        self.sheet: Optional[SignInSheet] = None            # the sign-in sheet, while there is one
        self.on_load_failed = on_load_failed                # given the address, the error's code and its description
        self.on_download = on_download
        self.on_away_changed = on_away_changed
        self.pinned = pinned                                # the joined server and its key, when there is one
        self.person_acted_at = 0.0
        self.asked_for = ("", 0.0)      # the last file the page asked for, and when
        if background:              # opened at login: only the menu bar item, from the start (this is the main thread)
            _set_in_dock(False)
        self._guard_pywebview()

    def _guard_pywebview(self) -> None:
        """Before pywebview makes the window: what it does on a page's behalf goes through this app's rules."""
        global _current
        _current = self
        cocoa.webbrowser = sites.only_when_clicked(self.person_acted)
        cocoa.js_bridge_call = sites.drop_bridge_call
        BrowserView.BrowserDelegate = _PageDelegate
        BrowserView.DownloadDelegate = _Download

    def person_acted(self) -> bool:
        return time.monotonic() - self.person_acted_at < CLICK_COUNTS_FOR

    def pinned_server(self) -> Optional[sites.PinnedServer]:
        """The joined server and the key it must show (mac_trust.py), or None."""
        return self.pinned() if self.pinned else None

    def _note_person(self, event: Any) -> Any:
        self.person_acted_at = time.monotonic()
        return event

    # ----------------------------------------------------------------- setup
    def install(self) -> None:
        AppHelper.callAfter(self._install)

    def _install(self) -> None:
        from webview.platforms.cocoa import BrowserView

        inst = BrowserView.instances.get(self.window.uid)
        if inst is None:
            AppHelper.callLater(0.05, self._install)
            return
        win, wk = inst.window, inst.webview
        self.ns_window, self.webview = win, wk

        # Listen to the page first: it says when it's ready to be shown.
        self.bridge = _Bridge.alloc().initWithCallback_(self._on_message)
        wk.configuration().userContentController().addScriptMessageHandler_name_(self.bridge, HANDLER)
        self.person_monitor = AppKit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
            AppKit.NSEventMaskLeftMouseDown | AppKit.NSEventMaskLeftMouseUp | AppKit.NSEventMaskKeyDown, self._note_person)

        # Edge to edge: a transparent title bar over the content, the window buttons in a taller bar (a toolbar with no
        # items, as in Mail), no title text.
        # pywebview paints the title bar's background (so it doesn't follow the window color); clear it.
        for view in win.contentView().superview().subviews():
            if "Titlebar" in type(view).__name__ and view.respondsToSelector_(b"setBackgroundColor:"):
                view.setBackgroundColor_(AppKit.NSColor.clearColor())
        win.setStyleMask_(win.styleMask() | AppKit.NSWindowStyleMaskFullSizeContentView)
        win.setTitlebarAppearsTransparent_(True)
        win.setTitleVisibility_(AppKit.NSWindowTitleHidden)
        toolbar = AppKit.NSToolbar.alloc().initWithIdentifier_("SyntropyHealth")
        toolbar.setShowsBaselineSeparator_(False)
        toolbar.setDisplayMode_(AppKit.NSToolbarDisplayModeIconOnly)
        self.toolbar_delegate = _ToolbarDelegate.alloc().initWithMaker_(self._back_item)    # the toolbar doesn't retain it
        toolbar.setDelegate_(self.toolbar_delegate)
        win.setToolbar_(toolbar)
        win.setToolbarStyle_(AppKit.NSWindowToolbarStyleUnified)

        # The sidebar material behind a transparent web view; the page paints everything but its sidebar.
        container = AppKit.NSView.alloc().initWithFrame_(win.contentView().frame())
        container.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
        effect = AppKit.NSVisualEffectView.alloc().initWithFrame_(container.bounds())
        effect.setMaterial_(AppKit.NSVisualEffectMaterialSidebar)
        effect.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
        effect.setState_(AppKit.NSVisualEffectStateFollowsWindowActiveState)
        effect.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
        container.addSubview_(effect)
        wk.removeFromSuperview()
        wk.setFrame_(container.bounds())
        wk.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
        wk.setValue_forKey_(False, "drawsBackground")
        container.addSubview_(wk)
        win.setContentView_(container)
        win.makeFirstResponder_(wk)

        self._may_fill_screen(True)
        # No swiping back: WebKit slides the whole page, and here the page includes the sidebar. ⌘[ and ⌘] go back and forward.
        wk.setAllowsBackForwardNavigationGestures_(False)
        if self.zoom != 1.0:
            wk.setPageZoom_(self.zoom)
        # Size and place are remembered between launches (and restored now, when saved before).
        win.setFrameAutosaveName_("Syntropy Health")

        self._menus()
        self._dock_menu()
        # The Dock's Quit and logging out arrive as this event.
        AppleEvents = Foundation.NSAppleEventManager.sharedAppleEventManager()
        AppleEvents.setEventHandler_andSelector_forEventClass_andEventID_(self.menu_target, b"quitAsked:withReply:", AEVT, QUIT)
        self.url_observer = _URLObserver.alloc().initWithCallback_(self._location_changed)
        wk.addObserver_forKeyPath_options_context_(self.url_observer, "URL", 0, None)
        # The page normally says it's ready before this. A server that takes longer to start says so in the window.
        AppHelper.callLater(1.5, self._show_if_hidden)

    def _show_if_hidden(self) -> None:
        if not self.shown and not self.background:
            self.show()

    def show(self) -> None:
        self.shown = True
        _set_in_dock(True)
        self.ns_window.makeKeyAndOrderFront_(None)
        AppKit.NSApp.activateIgnoringOtherApps_(True)

    def in_dock(self, on: bool) -> None:
        """In the Dock while the window is open, only in the menu bar while it's closed (from any thread)."""
        AppHelper.callAfter(_set_in_dock, on)

    # ----------------------------------------------------------------- the page
    def _on_message(self, msg: dict[str, Any]) -> None:
        # Only Syntropy Health's own pages (and the ones this app writes itself, which have no web origin) talk to the
        # window: a health system's sign-in page, or anything framed in a page, has no business renaming or moving it.
        if not msg.get("_main_frame") or not (msg.get("_own_page") or msg.get("_from") in self._home()):
            return
        kind = msg.get("type")
        if kind == "ready":
            if not self.shown and not self.background:
                self.show()
        elif kind == "theme":
            name = AppKit.NSAppearanceNameDarkAqua if msg.get("theme") == "dark" else AppKit.NSAppearanceNameAqua
            self.ns_window.setAppearance_(AppKit.NSAppearance.appearanceNamed_(name))
            if self.sheet:
                self.sheet.match_appearance()
        elif kind == "title":
            self.ns_window.setTitle_(str(msg.get("title") or "Syntropy Health")[:200])
        elif kind == "drag":
            event = AppKit.NSApp.currentEvent()
            if event is not None and event.type() in (AppKit.NSEventTypeLeftMouseDown, AppKit.NSEventTypeLeftMouseDragged):
                self.ns_window.performWindowDragWithEvent_(event)
        elif kind == "titlebar-double-click":
            action = AppKit.NSUserDefaults.standardUserDefaults().stringForKey_("AppleActionOnDoubleClick") or "Maximize"
            if action == "Minimize":
                self.ns_window.miniaturize_(None)
            elif action != "None":
                self.ns_window.zoom_(None)
        elif self.on_request:
            threading.Thread(target=self.on_request, args=(msg,), daemon=True).start()

    # ----------------------------------------------------------------- other sites
    def _home(self) -> set[tuple[str, str, int]]:
        return sites.home_origins(self.home_url()) if self.home_url else set()

    def open_in_sheet(self, action: Any) -> bool:
        """Whether a navigation the window was about to make has gone to the sign-in sheet instead. Not one meant for a new
        window (those leave for the browser), a download, or anything once the window is already on another site. A
        sheet needs a window on screen to attach to."""
        frame = action.targetFrame()
        if (frame is None or not frame.isMainFrame() or action.shouldPerformDownload() or self.away or self.ns_window is None
                or not self.ns_window.isVisible()
                or not sites.belongs_in_sheet(_url_text(action.request().URL()), self._home())):
            return False
        if self.sheet:
            self.sheet.load(action.request())
        else:
            self.sheet = SignInSheet(self.ns_window, self.webview, self._home, self.person_acted, self._sign_in_ended,
                                     self.pinned_server)
            self.sheet.open(action.request())
        return True

    def asked_twice(self, action: Any) -> bool:
        """Whether a file is asked for by the second click of a double-click: each would open a save panel of its own."""
        if not action.shouldPerformDownload():
            return False
        before, self.asked_for = self.asked_for, (_url_text(action.request().URL()), time.monotonic())
        return before[0] == self.asked_for[0] and self.asked_for[1] - before[1] < ASKED_TWICE

    def _sign_in_ended(self, route: Optional[str]) -> None:
        self.sheet = None
        # The page gets its button back, in case it's still the one showing.
        self.run_js("window.dispatchEvent(new CustomEvent('syntropy-sign-in-closed'))")
        if route:
            self._go_to(route)

    def _go_to(self, route: str) -> None:
        if self.away and self.home_url:     # setting the hash would only change another site's address
            url = AppKit.NSURL.URLWithString_(f"{self.home_url().rstrip('/')}/{route}")
            self.webview.loadRequest_(AppKit.NSURLRequest.requestWithURL_(url))
        else:
            self.run_js(f"location.hash = {json.dumps(route)}")

    def _location_changed(self) -> None:
        # pywebview empties the web view as it closes the window, which isn't going to another site: the title bar that
        # brings would make the frame macOS keeps for the next start shorter with each Quit.
        if self.window.uid not in BrowserView.instances:
            return
        url = _url_text(self.webview.URL())
        away = self.location.is_away(url)
        if away:
            self.ns_window.setTitle_(sites.site_name(url))        # where you are, as a browser would show it
        if away == self.away:
            return
        self.away = away
        self._may_fill_screen(not away)
        if self.on_away_changed:
            self.on_away_changed()
        win, toolbar = self.ns_window, self.ns_window.toolbar()
        # Changing whether the page runs under the title bar would grow or shrink the window by the title bar's height
        # (AppKit keeps the content's size): keep the window where it is. A full-screen window keeps its own frame.
        full_screen = bool(win.styleMask() & AppKit.NSWindowStyleMaskFullScreen)
        frame = win.frame()
        if away:
            # An ordinary title bar naming the site, with a back button beside the window buttons: the page starts
            # below it instead of under them, on a white page as in a browser (it may not paint a background).
            win.setStyleMask_(win.styleMask() & ~AppKit.NSWindowStyleMaskFullSizeContentView)
            win.setTitlebarAppearsTransparent_(False)
            win.setTitleVisibility_(AppKit.NSWindowTitleVisible)
            self.webview.setValue_forKey_(True, "drawsBackground")
            if toolbar is not None and not any(i.itemIdentifier() == BACK_ITEM for i in toolbar.items()):
                toolbar.insertItemWithItemIdentifier_atIndex_(BACK_ITEM, 0)
        else:
            if toolbar is not None:
                for index, item in enumerate(toolbar.items()):
                    if item.itemIdentifier() == BACK_ITEM:
                        toolbar.removeItemAtIndex_(index)
                        break
            self.webview.setValue_forKey_(False, "drawsBackground")
            win.setStyleMask_(win.styleMask() | AppKit.NSWindowStyleMaskFullSizeContentView)
            win.setTitlebarAppearsTransparent_(True)
            win.setTitleVisibility_(AppKit.NSWindowTitleHidden)
            win.setTitle_("Syntropy Health")           # until the page names itself again
        if not full_screen:
            win.setFrame_display_(frame, True)

    def _may_fill_screen(self, on: bool) -> None:
        """The app's page may (a scan, from its viewer), as in a browser: Esc brings the window back. Another site may not, or it
        could draw the whole screen itself, without the bar that names it."""
        preferences = self.webview.configuration().preferences()
        if preferences.respondsToSelector_(b"setElementFullscreenEnabled:"):      # macOS 12.3 and later
            preferences.setElementFullscreenEnabled_(on)

    def _back_item(self) -> Any:
        """The toolbar's back button: "‹ Syntropy Health", next to the window buttons."""
        item = AppKit.NSToolbarItem.alloc().initWithItemIdentifier_(BACK_ITEM)
        image = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_("chevron.backward", None)
        button = AppKit.NSButton.buttonWithTitle_image_target_action_("Syntropy Health", image, self.menu_target, "perform:")
        button.setIdentifier_("home")
        button.setImagePosition_(AppKit.NSImageLeading)
        button.setBezelStyle_(getattr(AppKit, "NSBezelStyleToolbar", AppKit.NSBezelStyleTexturedRounded))
        button.setToolTip_("Leave this page and go back to Syntropy Health")
        item.setView_(button)
        item.setLabel_("Syntropy Health")
        item.setToolTip_("Leave this page and go back to Syntropy Health")
        if item.respondsToSelector_(b"setNavigational:"):
            item.setNavigational_(True)               # at the leading edge, beside the window buttons
        return item

    def go_home(self) -> None:
        """Back to the last of Syntropy Health's own pages in this window's history, else its start page."""
        if self.sheet:
            return self.sheet.cancel()
        wk, home = self.webview, self._home()
        for item in reversed(list(wk.backForwardList().backList() or [])):
            if sites.origin(_url_text(item.URL())) in home:
                wk.goToBackForwardListItem_(item)
                return
        if self.home_url:
            url = AppKit.NSURL.URLWithString_(self.home_url().rstrip("/") + "/#/sources")
            wk.loadRequest_(AppKit.NSURLRequest.requestWithURL_(url))

    def go_home_soon(self) -> None:
        """go_home, from any thread."""
        AppHelper.callAfter(self.go_home)

    def run_js(self, script: str) -> None:
        if self.webview is not None:
            self.webview.evaluateJavaScript_completionHandler_(script, None)

    def go(self, route: str) -> None:
        self.show()
        if self.sheet:
            self.sheet.cancel()
        self._go_to(route)

    def quit_app(self) -> None:
        """AppKit won't quit with a sheet open, whoever asks, and says nothing about it: that would hold up logging out."""
        if self.sheet:
            self.sheet.cancel()
        AppKit.NSApp.terminate_(None)

    def _front_view(self) -> Any:
        """Where Back, Forward and Reload apply: the page a person is looking at."""
        return self.sheet.webview if self.sheet else self.webview

    def download_finished(self, ok: bool, name: str, reason: str) -> None:
        if self.on_download:
            return self.on_download(ok, name, reason)
        if ok:      # the page says so, if it's the app's
            self.run_js(f"window.dispatchEvent(new CustomEvent('syntropy-download', {{detail: {json.dumps(name)}}}))")
            return
        alert = AppKit.NSAlert.alloc().init()
        alert.setMessageText_(f"{name} wasn't saved")
        alert.setInformativeText_(f"The download didn't finish, so any file already there with that name hasn't been "
                                  f"changed. Try again. ({reason})")
        alert.runModal()

    def set_zoom(self, step: Optional[int]) -> None:
        if step is None:
            self.zoom = 1.0
        else:
            i = min(range(len(ZOOM_STEPS)), key=lambda k: abs(ZOOM_STEPS[k] - self.zoom))
            self.zoom = ZOOM_STEPS[max(0, min(len(ZOOM_STEPS) - 1, i + step))]
        self.webview.setPageZoom_(self.zoom)
        if self.sheet:
            self.sheet.webview.setPageZoom_(self.zoom)
        self.prefs.set("zoom", self.zoom)

    # ----------------------------------------------------------------- menus
    def _menus(self) -> None:
        actions: dict[str, Callable[[], None]] = {
            "settings": lambda: self.go("#/settings"),
            "new-chat": lambda: self.go("#/ask?new=1"),
            "add-data": lambda: self.go("#/sources"),
            "summary": lambda: self.go("#/report"),
            "find": lambda: (self.show(), self.run_js(FIND)),
            "back": lambda: self._front_view().goBack_(None),
            "home": self.go_home,
            "forward": lambda: self._front_view().goForward_(None),
            "reload": lambda: self._front_view().reload_(None),
            "zoom-in": lambda: self.set_zoom(1),
            "zoom-out": lambda: self.set_zoom(-1),
            "zoom-reset": lambda: self.set_zoom(None),
            "help": lambda: webbrowser.open(HELP_URL),
            # These may restart the server, which waits on the main thread: run them beside it.
            "browser": lambda: threading.Thread(target=self.tray_actions["browser"], daemon=True).start(),
            "lan": lambda: threading.Thread(target=self.tray_actions["lan"], daemon=True).start(),
            "switch": lambda: threading.Thread(target=self.tray_actions["switch"], daemon=True).start(),
            "updates": lambda: threading.Thread(target=self.tray_actions["updates"], daemon=True).start(),
            "uninstall": self.confirm_uninstall,
            "quit": self.quit_app,
        }
        for _, route in SECTIONS:
            actions[f"go-{route}"] = (lambda r=route: self.go(f"#/{r}"))
        self.menu_target = _MenuTarget.alloc().initWithActions_(actions)
        # Only the app's window is paired with a joined server: a browser would be turned away at its door.
        self.menu_target.hide_when = {"browser": lambda: bool(self.dock_menu_state().get("joined"))}

        def item(title: str, action: Optional[str] = None, key: str = "", mods: int = AppKit.NSEventModifierFlagCommand,
                 selector: Optional[str] = None) -> Any:
            it = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, selector or ("perform:" if action else None), key)
            it.setKeyEquivalentModifierMask_(mods)
            if action:
                it.setTarget_(self.menu_target)
                it.setRepresentedObject_(action)
            return it

        def menu(title: str, items: list[Any]) -> Any:
            m = AppKit.NSMenu.alloc().initWithTitle_(title)
            for it in items:
                m.addItem_(it if it is not None else AppKit.NSMenuItem.separatorItem())
            top = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, None, "")
            top.setSubmenu_(m)
            return top, m

        cmd, shift, opt, ctrl = (AppKit.NSEventModifierFlagCommand, AppKit.NSEventModifierFlagShift,
                                 AppKit.NSEventModifierFlagOption, AppKit.NSEventModifierFlagControl)
        main = AppKit.NSMenu.alloc().initWithTitle_("Main")
        services = AppKit.NSMenu.alloc().initWithTitle_("Services")
        services_item = item("Services")
        services_item.setSubmenu_(services)
        app_top, _ = menu("Syntropy Health", [
            item("About Syntropy Health", selector="orderFrontStandardAboutPanel:"),
            item("Check for Updates…", "updates"), None,
            item("Settings…", "settings", ","), None,
            services_item, None,
            item("Hide Syntropy Health", key="h", selector="hide:"),
            item("Hide Others", key="h", mods=cmd | opt, selector="hideOtherApplications:"),
            item("Show All", selector="unhideAllApplications:"), None,
            item("Uninstall Syntropy Health…", "uninstall"),
            item("Quit Syntropy Health", "quit", "q"),
        ])
        AppKit.NSApp.setServicesMenu_(services)
        file_top, _ = menu("File", [
            item("New Chat", "new-chat", "n"),
            item("Add Data…", "add-data", "n", cmd | shift),
            item("Visit Summary", "summary", "p", cmd | shift), None,
            item("Open in Browser", "browser", "o", cmd | shift), None,
            item("Close Window", key="w", selector="performClose:"),
        ])
        edit_top, _ = menu("Edit", [
            item("Undo", key="z", selector="undo:"), item("Redo", key="z", mods=cmd | shift, selector="redo:"), None,
            item("Cut", key="x", selector="cut:"), item("Copy", key="c", selector="copy:"),
            item("Paste", key="v", selector="paste:"), item("Select All", key="a", selector="selectAll:"), None,
            item("Find…", "find", "f"),
        ])
        view_top, _ = menu("View", [
            item("Reload", "reload", "r"), None,
            item("Actual Size", "zoom-reset", "0"), item("Zoom In", "zoom-in", "="), item("Zoom Out", "zoom-out", "-"), None,
            item("Enter Full Screen", key="f", mods=cmd | ctrl, selector="toggleFullScreen:"),
        ])
        go_top, _ = menu("Go", [
            item("Back", "back", "["), item("Forward", "forward", "]"),
            item("Back to Syntropy Health", "home", "h", cmd | shift), None,
            *[item(title, f"go-{route}", str(i + 1)) for i, (title, route) in enumerate(SECTIONS)], None,
            item("Settings", "settings", ""),
        ])
        window_top, window_menu = menu("Window", [
            item("Minimize", key="m", selector="performMiniaturize:"), item("Zoom", selector="performZoom:"), None,
            item("Bring All to Front", selector="arrangeInFront:"),
        ])
        help_top, help_menu = menu("Help", [item("Syntropy Health Help", "help", "?")])
        for top in (app_top, file_top, edit_top, view_top, go_top, window_top, help_top):
            main.addItem_(top)
        AppKit.NSApp.setMainMenu_(main)
        AppKit.NSApp.setWindowsMenu_(window_menu)
        AppKit.NSApp.setHelpMenu_(help_menu)

    def confirm_uninstall(self) -> None:
        """Uninstall Syntropy Health… in the app menu. Keeping the data is the default: it's the only copy of anything
        added here (journal entries, lab results typed in, the iPhone's history beyond what it keeps)."""
        if not self.on_uninstall:
            return
        self.show()
        joined = bool(self.dock_menu_state().get("joined"))
        ask = AppKit.NSAlert.alloc().init()
        ask.setMessageText_("Uninstall Syntropy Health?")
        ask.setInformativeText_(
            "Syntropy Health will quit, stop opening at login and move to the Trash."
            + ("" if joined else " Your phone stops syncing to this Mac.")
            + "\n\nYour health data stays on this Mac unless you choose to delete it, so it's there if you install "
              "Syntropy Health again.")
        ask.addButtonWithTitle_("Uninstall")
        ask.addButtonWithTitle_("Cancel")
        ask.setShowsSuppressionButton_(True)
        ask.suppressionButton().setTitle_("Also delete my health data from this Mac")
        if ask.runModal() != AppKit.NSAlertFirstButtonReturn:
            return
        erase = ask.suppressionButton().state() == AppKit.NSControlStateValueOn
        if erase:
            sure = AppKit.NSAlert.alloc().init()
            sure.setAlertStyle_(AppKit.NSAlertStyleCritical)
            sure.setMessageText_("Delete all of Syntropy Health's data on this Mac?")
            sure.setInformativeText_(
                "Every profile, account, record, wearable sample and setting Syntropy Health keeps on this Mac is "
                "permanently deleted. This can't be undone.\n\nTo keep a copy, choose Cancel and download a backup "
                "from Settings → Your data first.")
            delete = sure.addButtonWithTitle_("Delete and Uninstall")
            if delete.respondsToSelector_(b"setHasDestructiveAction:"):          # macOS 11+
                delete.setHasDestructiveAction_(True)
            delete.setKeyEquivalent_("")                 # Return cancels: deleting takes a click
            sure.addButtonWithTitle_("Cancel").setKeyEquivalent_("\r")
            if sure.runModal() != AppKit.NSAlertFirstButtonReturn:
                return
        # Stopping the server waits for it; the main thread must keep running meanwhile.
        threading.Thread(target=self.on_uninstall, args=(erase,), daemon=True).start()

    def forget_website_data(self, bundle_id: str) -> None:
        """Deletes what the window itself kept (sign-in cookies, page preferences, its cache) and the app's macOS
        preferences (the window's size and place). Call from another thread: waits until WebKit is done."""
        done = threading.Event()

        def remove() -> None:
            import WebKit
            store = WebKit.WKWebsiteDataStore.defaultDataStore()
            store.removeDataOfTypes_modifiedSince_completionHandler_(
                WebKit.WKWebsiteDataStore.allWebsiteDataTypes(), AppKit.NSDate.distantPast(), done.set)
            AppKit.NSUserDefaults.standardUserDefaults().removePersistentDomainForName_(bundle_id)

        AppHelper.callAfter(remove)
        done.wait(10)

    def forget_site_data(self, url: str) -> None:
        """Leaving a joined server: what the window kept for that server's host (its cookies, storage and cache) goes,
        and nothing of any other host's. (Cookies belong to a host, whatever its port.) Call from another thread: waits
        until WebKit is done."""
        here = sites.origin(url)
        if here is None or self.webview is None:
            return
        host = here[1]
        done = threading.Event()

        def remove() -> None:
            store = self.webview.configuration().websiteDataStore()
            kinds = WebKit.WKWebsiteDataStore.allWebsiteDataTypes()

            def cookies_next() -> None:
                cookie_store = store.httpCookieStore()

                def got(cookies: Any) -> None:
                    mine = [c for c in (cookies or []) if str(c.domain()).lower().lstrip(".") == host]
                    left = [len(mine)]
                    if not mine:
                        return done.set()

                    def one_gone() -> None:
                        left[0] -= 1
                        if not left[0]:
                            done.set()

                    for cookie in mine:
                        cookie_store.deleteCookie_completionHandler_(cookie, one_gone)

                cookie_store.getAllCookies_(got)

            def fetched(records: Any) -> None:
                mine = [r for r in (records or []) if str(r.displayName()).lower() in (host, host.rstrip("."))]
                store.removeDataOfTypes_forDataRecords_completionHandler_(kinds, mine, cookies_next)

            store.fetchDataRecordsOfTypes_completionHandler_(kinds, fetched)

        AppHelper.callAfter(remove)
        done.wait(10)

    def _dock_menu(self) -> None:
        """Right-clicking the Dock icon: the network switch and Open in Browser, like the menu bar item."""
        owner = self

        def dock_menu(_self: Any, _app: Any) -> Any:
            state = owner.dock_menu_state()
            m = AppKit.NSMenu.alloc().init()
            if state.get("joined"):
                switch = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Use a Different Server…", "perform:", "")
                switch.setTarget_(owner.menu_target)
                switch.setRepresentedObject_("switch")
                m.addItem_(switch)
                return m
            lan = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Let Your iPhone and Other Devices Connect", "perform:", "")
            lan.setTarget_(owner.menu_target)
            lan.setRepresentedObject_("lan")
            lan.setState_(AppKit.NSControlStateValueOn if state.get("lan") else AppKit.NSControlStateValueOff)
            m.addItem_(lan)
            browser = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Open in Browser", "perform:", "")
            browser.setTarget_(owner.menu_target)
            browser.setRepresentedObject_("browser")
            m.addItem_(browser)
            return m

        from webview.platforms.cocoa import BrowserView
        objc.classAddMethods(BrowserView.AppDelegate, [
            objc.selector(dock_menu, selector=b"applicationDockMenu:", signature=b"@@:@"),
        ])
