"""
The Windows window's dealings with web pages, where pywebview's defaults would let a page do too much and leave a
person stranded on a sign-in page:

- The title bar names any other site, and a bar with a back button appears under it (the tray menu offers the same).
  pywebview turns off the browser's keys and menus outside debugging, so nothing else in the window can go back.
- A page can't start another program: the WebView2 event for external schemes is refused, and a link only leaves the
  window when a person clicked it (sites.py).
- pywebview's bridge, which any page can reach, is dropped. Only pages the app writes itself are listened to. (Joining
  a household server goes through this computer's own server instead: see app/api/desktop.py.)
- Something a page puts full screen (a scan, from its viewer) takes the window full screen with it, as in a browser.
- The app's page asking for a folder (Scans' "A folder or a disc") gets the window's own dialog. WebView2's ends with
  "Upload 30 files to this site? ... Do this only if you trust the site", which nothing turns off.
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
- What pywebview leaves out that a Windows app has: the window opens whole and centered on the screen, and next time where
  it was left; it comes back from the tray or the taskbar the size it was; Ctrl with + - 0 zooms, and the zoom is kept;
  the browser's own keys (reload, print, back) work, and a right click offers copy and paste; the title bar follows the
  app's theme. The page says which theme that is (that, and asking for a folder, is all it can tell the app: see
  page_said). A file being saved keeps its ending, and the page says when it's there, where Edge's list of downloads
  would cover the page.
- A runtime too old to report certificate errors at all can't hold a server to its key: the app then doesn't open a
  joined server (it says WebView2 needs updating), and the window refuses to go there.

Written against pywebview's EdgeChrome class, given as an argument so the rules can be tested without Windows.
"""

from __future__ import annotations

import json
import logging
import ntpath
import threading
from typing import Any, Callable, Optional

import sites

log = logging.getLogger("syntropy.desktop")

APP_NAME = "Syntropy Health"
SIZE = (1280, 860)             # the window's first size and its smallest, at 100% scaling
SMALLEST = (900, 600)
ZOOM = (0.5, 2.0)              # how far a kept zoom may go
MENU_ITEMS = {"undo", "redo", "cut", "copy", "paste", "pasteAndMatchStyle", "selectAll", "copyLinkLocation", "spellCheckSuggestion"}
Rect = tuple[int, int, int, int]       # x, y, width, height, in the screen's own pixels

# Run in every page as it starts. A click on a folder input goes to WindowsWindow.choose_folder instead of WebView2's
# dialog, in the app's own pages (they say which window they're in): another site's input keeps the browser's.
ASK_FOR_FOLDER = """
document.addEventListener("click", (e) => {
  const input = e.target;
  if (e.defaultPrevented || document.documentElement.dataset.shell !== "windows" || input.type !== "file" || !input.webkitdirectory) return;
  e.preventDefault();
  window.syntropyFolderInput = input;
  window.chrome.webview.postMessage(JSON.stringify({ type: "choose-folder" }));
});"""


def _text(value: Any) -> str:
    return str(value) if value is not None else ""


def placement(saved: Any, areas: list[Rect], scale: float) -> Rect:
    """Where the window goes: where it was left, if its title bar can still be reached there, else centered on the main
    screen. Never larger than the screen. ``areas`` are the screens without their taskbars, the main one first."""
    if isinstance(saved, dict):
        values = [saved.get(k) for k in ("x", "y", "width", "height")]
        if all(isinstance(v, int) and not isinstance(v, bool) for v in values) and values[2] > 0 and values[3] > 0:
            x, y, width, height = values
            for area in areas:
                left, top, wide, high = area
                seen = min(x + width, left + wide) - max(x, left)
                if seen < min(width, 160 * scale) or y + 8 * scale < top or y + 32 * scale > top + high:
                    continue
                least = smallest(area, scale)
                fitted = (min(max(width, least[0]), wide), min(max(height, least[1]), high))
                if fitted == (width, height):
                    return x, y, width, height
                # The screen is smaller now, or the scaling larger: whole on the screen again.
                return max(left, min(x, left + wide - fitted[0])), max(top, min(y, top + high - fitted[1])), *fitted
    left, top, wide, high = areas[0]
    width, height = min(int(SIZE[0] * scale), int(wide * 0.94)), min(int(SIZE[1] * scale), int(high * 0.94))
    return left + (wide - width) // 2, top + (high - height) // 2, width, height


def smallest(area: Rect, scale: float) -> tuple[int, int]:
    """The least the window can be made, on a screen: less than usual where that wouldn't fit."""
    return min(int(SMALLEST[0] * scale), int(area[2] * 0.94)), min(int(SMALLEST[1] * scale), int(area[3] * 0.94))


def follow_each_screen() -> None:
    """Asks Windows to say when the window's scaling changes, before there's any window. pywebview only reads the main screen's as
    it starts: on another screen, or once a laptop is docked, Windows then stretched a picture of the window, blurred."""
    try:
        import ctypes
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))       # PER_MONITOR_AWARE_V2
    except Exception:  # noqa: BLE001 - Windows 10 before 1703
        log.info("This Windows doesn't tell a window about its screen's scaling")


def on_scale_change(hwnd: int, changed: Callable[[int, Rect], None]) -> Any:
    """Calls ``changed`` with the new dots per inch and where Windows would put the window (WM_DPICHANGED), which this
    WinForms leaves alone. The answer has to be kept for as long as the window."""
    import ctypes
    from ctypes import wintypes

    procedure = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t,
                                   ctypes.c_size_t, ctypes.c_size_t)
    rest = ctypes.windll.comctl32.DefSubclassProc
    rest.restype, rest.argtypes = ctypes.c_ssize_t, [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]

    def handle(window: int, message: int, wide: int, long: int, _id: int, _data: int) -> int:
        if message == 0x02E0:
            try:
                at = wintypes.RECT.from_address(long)
                changed(wide & 0xFFFF, (at.left, at.top, at.right - at.left, at.bottom - at.top))
                return 0
            except Exception:  # noqa: BLE001 - never out into Windows
                log.exception("Couldn't follow the screen's scaling")
        return int(rest(window, message, wide, long))

    kept = procedure(handle)
    ctypes.windll.comctl32.SetWindowSubclass(wintypes.HWND(hwnd), kept, ctypes.c_size_t(1), ctypes.c_size_t(0))
    return kept


def guard_edge(edge_class: Any, module: Any, on_source: Callable[[str], None],
               on_own_message: Callable[[dict[str, Any]], None],
               on_view_failed: Optional[Callable[[str], None]] = None,
               pinned: Optional[Callable[[], Optional[sites.PinnedServer]]] = None,
               keys: Optional["KeyChecks"] = None,
               on_page_message: Optional[Callable[[str, dict[str, Any]], None]] = None,
               on_view_ready: Optional[Callable[[Any], None]] = None,
               on_download: Optional[Callable[[Any, Any], None]] = None) -> None:
    """Replaces what pywebview subscribes to WebView2's events. It looks each handler up when the view is ready, so this
    has to run before webview.start. ``module`` is webview.platforms.edgechromium. ``pinned`` says which household
    server this computer joined, and its key; ``keys`` hears whether this runtime can hold it to that key.
    ``on_page_message`` gets what any page said, with that page's address, on the window's thread; ``on_view_ready`` the
    WebView2 control once it has started; ``on_download`` a download about to start, with the window it's in."""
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
            if not isinstance(message, dict):
                return
            if sites.is_own_page_token(message.pop("token", None)):
                message["_own_page"] = True
                threading.Thread(target=on_own_message, args=(message,), daemon=True).start()
            elif on_page_message:
                on_page_message(_text(args.Source), message)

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
                form = getattr(self, "form", None)
                _subscribe(sender.CoreWebView2, "ContainsFullScreenElementChanged", lambda core, _a: follow_full_screen(form, core))
                if on_view_ready:
                    on_view_ready(sender)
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
    if on_download:
        edge_class.on_download_starting = lambda self, _sender, args: on_download(self.form, args)


def allow_keys_and_menus(core: Any) -> None:
    """The keys of a browser and its menu on text and links, which pywebview turns off outside debugging. The page keeps the
    menu from opening anywhere else (app.js). Developer tools stay off."""
    try:
        core.Settings.AreBrowserAcceleratorKeysEnabled = True
        # Without the event that trims it, the menu would offer Save as, Print, and an Inspect that does nothing.
        core.Settings.AreDefaultContextMenusEnabled = _subscribe(core, "ContextMenuRequested", trim_menu)
    except Exception:  # noqa: BLE001 - the window works without them
        log.exception("Couldn't turn on the window's keys and menus")


def trim_menu(_sender: Any, args: Any) -> None:
    """Only what edits text or copies it, or a link."""
    try:
        items = args.MenuItems
        for index in reversed(range(items.Count)):
            item = items[index]
            last_or_double = index == items.Count - 1 or _is_separator(items[index + 1])
            if (last_or_double or index == 0) if _is_separator(item) else _text(item.Name) not in MENU_ITEMS:
                items.RemoveAt(index)
        while items.Count and _is_separator(items[0]):
            items.RemoveAt(0)
        if not items.Count:
            args.Handled = True
    except Exception:  # noqa: BLE001 - WebView2's own menu, then
        log.exception("Couldn't trim the menu")


def _is_separator(item: Any) -> bool:
    return _text(item.Kind).endswith("Separator")


def downloads_folder() -> Optional[str]:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as key:
            return winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")[0]
    except (ImportError, OSError):
        return None


def refuse_external_scheme(_sender: Any, args: Any) -> None:
    args.Cancel = True
    log.warning("Refused a page's attempt to start another program")


def follow_full_screen(form: Any, core: Any) -> None:
    """A page put something full screen (a scan, from its viewer's button) or took it out: the window goes full screen
    with it, or back, as a browser's would. WebView2 by itself only stretches it over the web view, under the title bar,
    and this window has no other way to full screen. ``form`` is pywebview's window (its BrowserView).

    pywebview's full screen leaves two things to do. For its shadow, a window has DWM drawing its frame (its non-client
    rendering) one pixel inside each edge, which full screen shows as a see-through line round the screen: that's turned
    off while full screen and on again after. And a maximized window comes back only as big as it was, no longer
    maximized: it's maximized again, over the size it had before."""
    try:
        wanted = bool(core.ContainsFullScreenElement)
        if form is None or wanted == bool(getattr(form, "is_fullscreen", False)):
            return
        shadow = bool(getattr(getattr(form, "pywebview_window", None), "shadow", True))
        if wanted:
            state = form.WindowState
            form.syntropy_restore = form.RestoreBounds if state == type(state).Maximized else None
            form.toggle_fullscreen()
            if shadow:
                frame_drawn(form, False)
        else:
            form.toggle_fullscreen()
            if shadow:
                frame_drawn(form, True)
            restore = getattr(form, "syntropy_restore", None)
            form.syntropy_restore = None
            if restore is not None:
                form.Bounds = restore
                form.WindowState = type(form.WindowState).Maximized
    except Exception:  # noqa: BLE001 - the page is still shown, over the web view
        log.exception("Couldn't take the window into or out of full screen with the page")


DWMWA_NCRENDERING_POLICY, DWMNCRP_DISABLED, DWMNCRP_ENABLED = 2, 1, 2
SWP_FRAME_ONLY = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020     # no size, move, order or activation; the frame changed


def frame_drawn(form: Any, drawn: bool) -> None:
    """Whether DWM draws the window's frame: pywebview has it on, for a window's shadow."""
    import ctypes

    handle = form.Handle.ToInt32()
    policy = ctypes.c_int(DWMNCRP_ENABLED if drawn else DWMNCRP_DISABLED)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, DWMWA_NCRENDERING_POLICY, ctypes.byref(policy), ctypes.sizeof(policy))
    ctypes.windll.user32.SetWindowPos(handle, None, 0, 0, 0, 0, SWP_FRAME_ONLY)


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
    remembered for the session too. scripts/check_windows_pin.py runs these against this code itself, in the windows
    CI job, where all of them held on 2026-12-01."""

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
                 pinned: Optional[Callable[[], Optional[sites.PinnedServer]]] = None, prefs: Any = None):
        self.window = window
        self.prefs = prefs
        self.dark: Optional[bool] = None        # the page's theme, once it has said
        self.scaling: Any = None                # what hears of a change in the screen's scaling (on_scale_change)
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
        follow_each_screen()
        import webview.platforms.winforms  # noqa: F401 - loads what EdgeChrome needs, in pywebview's own order
        from webview.platforms import edgechromium

        edgechromium.webbrowser = sites.only_when_clicked(lambda: True)     # on_new_window_request has already asked
        guard_edge(edgechromium.EdgeChrome, edgechromium, self.source_changed, self.on_request, self.on_view_failed,
                   self.pinned, self.keys, self.page_said, self.view_ready, self.save_download)
        self.window.events.before_show += self.place

    # ----------------------------------------------------------------- where it is
    def place(self) -> None:
        """Before the window first shows, on its own thread. pywebview asks for a centered window too late to get one:
        Windows put it where it liked, larger than a small screen, with the close button off the edge."""
        try:
            import System.Windows.Forms as WinForms
            from System.Drawing import Point, Size

            form = self.form()
            screens = sorted(WinForms.Screen.AllScreens, key=lambda s: not s.Primary)
            areas = [(s.WorkingArea.X, s.WorkingArea.Y, s.WorkingArea.Width, s.WorkingArea.Height) for s in screens]
            saved = self.prefs.get("window") if self.prefs else None
            form.StartPosition = WinForms.FormStartPosition.Manual
            form.MinimumSize = Size(0, 0)
            for _screen in range(2):        # moving it to a screen scaled differently changes what fits there
                scale = form._scale
                x, y, width, height = placement(saved, areas, scale)
                form.Location = Point(x, y)
                if form._scale == scale:
                    break
            form.Size = Size(width, height)
            form.MinimumSize = Size(*smallest(self.area_of(form), form._scale))
            self.scaling = on_scale_change(form.Handle.ToInt64(), lambda dpi, rect: self.rescale(form, dpi / 96, rect))
            if isinstance(saved, dict) and saved.get("maximized") is True:
                form.WindowState = WinForms.FormWindowState.Maximized
            form.ResizeEnd += lambda *_: self.keep_place(form)      # a drag of the window or its edge has ended
        except Exception:  # noqa: BLE001 - it still opens, where Windows puts it
            log.exception("Couldn't place the window")

    @staticmethod
    def area_of(form: Any) -> Rect:
        import System.Windows.Forms as WinForms

        area = WinForms.Screen.FromControl(form).WorkingArea
        return area.X, area.Y, area.Width, area.Height

    def rescale(self, form: Any, scale: float, rect: Rect) -> None:
        """The window went to a screen scaled differently, or this one's scaling was changed: the same size to the eye."""
        from System.Drawing import Rectangle, Size

        form.MinimumSize = Size(0, 0)
        form.Bounds = Rectangle(*rect)
        form.MinimumSize = Size(*smallest(self.area_of(form), scale))

    def remember_place(self) -> None:
        """As the window closes, or the app quits."""
        self.on_ui(lambda: self.keep_place(self.form()))

    def keep_place(self, form: Any) -> None:
        state = _text(form.WindowState)
        if self.prefs is None or state == "Minimized":      # it was kept when it was last on screen
            return
        at = form.Bounds if state == "Normal" else form.RestoreBounds
        place = {"x": at.X, "y": at.Y, "width": at.Width, "height": at.Height, "maximized": state == "Maximized"}
        if place != self.prefs.get("window"):
            self.prefs.set("window", place)

    def bring_back(self) -> None:
        """Out of the taskbar, as large as it was. pywebview's restore() also undoes a window made to fill the screen."""
        def run() -> None:
            form = self.form()
            if _text(form.WindowState) == "Minimized":
                import ctypes
                ctypes.windll.user32.ShowWindow(form.Handle.ToInt32(), 9)      # SW_RESTORE: to the state before
                form.Activate()

        self.on_ui(run)

    # ----------------------------------------------------------------- the page's zoom and theme
    def view_ready(self, view: Any) -> None:
        allow_keys_and_menus(view.CoreWebView2)
        try:
            view.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync(ASK_FOR_FOLDER)
        except Exception:  # noqa: BLE001 - WebView2's own dialog, then
            log.exception("Couldn't take over choosing a folder")
        try:
            if self.prefs:
                view.ZoomFactor = self.prefs.number("zoom", 1.0, *ZOOM)
                view.ZoomFactorChanged += lambda *_: self.keep_zoom(view)
        except Exception:  # noqa: BLE001
            log.exception("Couldn't set the window's zoom")

    def keep_zoom(self, view: Any) -> None:
        zoom = round(float(view.ZoomFactor), 2)
        if not self.away and zoom != self.prefs.number("zoom", 1.0, *ZOOM) and ZOOM[0] <= zoom <= ZOOM[1]:
            self.prefs.set("zoom", zoom)

    def page_said(self, source: str, message: dict[str, Any]) -> None:
        """Only the app's own pages, and only two things: which theme they show, which colours the title bar and what's behind
        the page, and that someone wants to choose a folder."""
        if self.away or sites.origin(source) not in sites.home_origins(self.home_url()):
            return
        if message.get("type") == "choose-folder":
            return self.choose_folder()
        if message.get("type") != "theme" or message.get("theme") not in ("light", "dark"):
            return
        dark = message["theme"] == "dark"
        if dark == self.dark:
            return
        self.dark = dark
        try:
            from System.Drawing import ColorTranslator

            form = self.form()
            form.is_dark_theme = lambda: self.dark      # pywebview asks this again whenever Windows' own theme changes
            form.update_title_bar_theme()
            self.home_colour = ColorTranslator.FromHtml("#0b0b0e" if dark else "#f6f7f9")
            form.BackColor = self.home_colour
            form.browser.webview.DefaultBackgroundColor = self.home_colour
        except Exception:  # noqa: BLE001 - only colours
            log.exception("Couldn't match the title bar to the page")

    # ----------------------------------------------------------------- choosing a folder
    def choose_folder(self) -> None:
        """The folder goes to the very input that was clicked, as if WebView2's own dialog had put it there. The input is
        found before anyone's asked: should its page have gone by the time there's an answer, so has the input, and the
        folder isn't given to whatever page came after it."""
        core = self.keys.core

        def found(answer: Optional[str]) -> None:
            element = (json.loads(answer or "{}").get("result") or {}).get("objectId")
            if element:
                self.on_ui(lambda: self.give_folder(core, element))
            else:
                log.warning("Couldn't find the page's folder input")

        devtools(core, "Runtime.evaluate", json.dumps({"expression": "window.syntropyFolderInput"}), found)

    def give_folder(self, core: Any, element: str) -> None:
        folder = self.ask_folder()
        if not folder:
            return

        def given(answer: Optional[str]) -> None:
            if answer is None:
                log.warning("Couldn't give the page the folder that was chosen")

        devtools(core, "DOM.setFileInputFiles", json.dumps({"files": [folder], "objectId": element}), given)

    def ask_folder(self) -> Optional[str]:
        from webview.platforms.winforms import OpenFolderDialog

        chosen = OpenFolderDialog.show(self.form())       # opens where the last one was left
        return _text(chosen[0]) if chosen else None

    # ----------------------------------------------------------------- saving a file
    def save_download(self, form: Any, args: Any) -> None:
        """Asks where, then says how it went, as on a Mac: in the page, or in a message if it didn't work."""
        home = not self.away
        args.Handled = home         # Edge's own list, elsewhere: another site's page can't say it
        chosen = self.ask_where(form, ntpath.basename(_text(args.ResultFilePath)))
        if not chosen:
            args.Cancel = True
            return
        args.ResultFilePath = chosen
        name, operation = ntpath.basename(chosen), args.DownloadOperation

        def changed(*_: Any) -> None:
            state = _text(operation.State)
            if state == "Completed" and home:
                form.browser.webview.ExecuteScriptAsync(f"window.dispatchEvent(new CustomEvent('syntropy-download', {{detail: {json.dumps(name)}}}))")
            elif state == "Interrupted" and home:
                log.warning("A download failed: %s", _text(operation.InterruptReason))
                self.say(form, f"{name} wasn't saved", "The download didn't finish. Try again, or save it somewhere else.")

        operation.StateChanged += changed

    def ask_where(self, form: Any, name: str) -> Optional[str]:
        import System.Windows.Forms as WinForms

        ending = ntpath.splitext(name)[1].lstrip(".").lower()
        dialog = WinForms.SaveFileDialog()
        folder = downloads_folder()
        if folder:
            dialog.InitialDirectory = folder
        # With the ending named, one that's typed over is put back: the file would otherwise open in nothing.
        dialog.Filter = (f"{ending.upper()} file (*.{ending})|*.{ending}|" if ending.isalnum() else "") + "All files (*.*)|*.*"
        dialog.DefaultExt = ending
        dialog.RestoreDirectory = True
        dialog.FileName = name
        return _text(dialog.FileName) if dialog.ShowDialog(form) == WinForms.DialogResult.OK else None

    def say(self, form: Any, title: str, text: str) -> None:
        import System.Windows.Forms as WinForms

        WinForms.MessageBox.Show(form, text, title, WinForms.MessageBoxButtons.OK, getattr(WinForms.MessageBoxIcon, "Warning"))

    def form(self) -> Any:
        from webview.platforms.winforms import BrowserView

        return BrowserView.instances.get(self.window.uid)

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
        form = self.form()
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
        form = self.form()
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
