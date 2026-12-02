"""
Which site the app's window is showing, and what a page may do to the app. The same rules on a Mac and on Windows.

- Syntropy Health's own pages are the ones whose origin is the home address, and the few pages the app writes itself
  (starting up, can't start, can't reach the server). Everything else is another site, including pages with no origin
  of their own: blob:, data: and about:blank. Another site always shows its name and a way back.
- Pages the app writes itself carry OWN_PAGE_TOKEN, made anew each time the app starts. No other page can read it, so
  it's what lets them ask the app for something (try again, restore a backup) without a web origin to check.
- The window never starts another program by itself. A link leaves the window only as http, https or mailto, in the
  default browser or mail app, and only when a person clicked it.
- A household server this computer joined is reached at its network door, HTTPS with a key nothing vouches for. The web
  view takes that address only with the key this computer paired with (PinnedServer), and nothing else changes: every
  other site gets the system's own certificate checks.
"""

from __future__ import annotations

import hmac
import logging
import secrets
import types
import urllib.parse
import webbrowser
from typing import Any, Callable, Optional

log = logging.getLogger("syntropy.desktop")

Origin = tuple[str, str, int]

OWN_PAGE_TOKEN = secrets.token_urlsafe(24)
EXTERNAL_SCHEMES = {"http", "https", "mailto"}


def is_own_page_token(value: Any) -> bool:
    return isinstance(value, str) and hmac.compare_digest(value.encode(), OWN_PAGE_TOKEN.encode())


def canonical_host(host: Any) -> Optional[str]:
    """A host as the web view's address has it (app.services.joining.canonical_host): 0xC0.0xA8.1.20 is 192.168.1.20."""
    from app.services.joining import canonical_host as canonical
    return canonical(str(host or ""))


def url_host(host: str) -> str:
    """A canonical host as it's written in an address: IPv6 in brackets."""
    return f"[{host}]" if ":" in host else host


def origin(url: Optional[str]) -> Optional[Origin]:
    """An http or https address's origin, its host in canonical form; None for anything else, or an address that can't
    be read."""
    try:
        parts = urllib.parse.urlsplit(url or "")
        scheme = parts.scheme.lower()
        if scheme not in ("http", "https") or not parts.hostname:
            return None
        host = canonical_host(parts.hostname)
        if host is None:
            return None
        return scheme, host, parts.port or {"http": 80, "https": 443}[scheme]
    except ValueError:
        return None


def home_origins(home_url: Optional[str]) -> set[Origin]:
    home = origin(home_url)
    if home is None:
        return set()
    if home[1] in ("localhost", "127.0.0.1"):       # this computer's server answers to both names
        return {(home[0], name, home[2]) for name in ("localhost", "127.0.0.1")}
    return {home}


def site_name(url: Optional[str]) -> str:
    """What the title bar says on another site: its host, as a browser would show it. A blob: page belongs to the site
    that made it; about:blank and data: pages belong to nobody, and say so."""
    text = url or ""
    if text.lower().startswith("blob:"):
        text = text[5:]
    here = origin(text)
    if here:
        return here[1]
    return "A page with no address"


class Location:
    """Whether the window is away from Syntropy Health's own pages."""

    def __init__(self, home_url: Callable[[], Optional[str]], own_page: bool = False):
        self.home_url = home_url
        self.own_page = own_page

    def showing_own_page(self) -> None:
        """Call just before loading a page the app wrote: those report about:blank or a file address, which from
        anything else would count as another site."""
        self.own_page = True

    def is_away(self, url: Optional[str]) -> bool:
        if not url:
            return False        # nothing has loaded yet
        here = origin(url)
        if here is None:
            # The app's pages report about:blank or a file address. A blob: page is always written by whatever made it.
            return not self.own_page or url.lower().startswith("blob:")
        self.own_page = False
        return here not in home_origins(self.home_url())


# ---------------------------------------------------------------------------
# The joined server's key
# ---------------------------------------------------------------------------

class PinnedServer:
    """The household server this computer joined: its door's address, and the key it showed when this computer paired
    (app.core.tls.pin_of). The window's web view (mac_trust.py on a Mac, windows_window.py on Windows) accepts a
    connection to that address only when the server shows that key, and says so when it doesn't (``on_refused``)."""

    def __init__(self, url: str, pin: str, on_refused: Optional[Callable[[], None]] = None):
        self.url = url
        self.origin = origin(url)
        self.pin = pin
        self.on_refused = on_refused

    def covers(self, scheme: Any, host: Any, port: Any) -> bool:
        """Whether a connection to this place is to the joined server's door. Hosts are compared in canonical form, so
        any spelling of the address the web view might be given is the same place. Never raises."""
        try:
            scheme = str(scheme or "").lower()
            place = (scheme, canonical_host(host), int(port or 0) or {"http": 80, "https": 443}.get(scheme, 0))
        except Exception:  # noqa: BLE001 - not this place, then; the caller decides what that means
            return False
        return self.origin is not None and self.origin[0] == "https" and place[1] is not None and place == self.origin

    def covers_url(self, url: Optional[str]) -> bool:
        try:
            here = origin(url)
        except Exception:  # noqa: BLE001
            return False
        return here is not None and self.covers(*here)

    def matches_der(self, der: Optional[bytes]) -> bool:
        if not der:
            return False
        try:
            from app.services.joining import pin_of_der
            seen = pin_of_der(bytes(der))
        except Exception:  # noqa: BLE001 - a certificate that can't be read is no match
            return False
        return hmac.compare_digest(seen.encode(), self.pin.encode())

    def matches_pem(self, pem: Optional[str]) -> bool:
        try:
            from cryptography import x509
            from cryptography.hazmat.primitives import serialization
            der = x509.load_pem_x509_certificate(str(pem or "").encode()).public_bytes(serialization.Encoding.DER)
        except Exception:  # noqa: BLE001
            return False
        return self.matches_der(der)

    def refused(self) -> None:
        log.warning("The joined server's address showed another key than the one this computer paired with: refused")
        if self.on_refused:
            try:
                self.on_refused()
            except Exception:  # noqa: BLE001 - the refusal itself stands whatever happens to the message
                log.exception("Couldn't say that the server's key changed")


# ---------------------------------------------------------------------------
# Links leaving the window
# ---------------------------------------------------------------------------

def may_leave(url: Any) -> bool:
    scheme = urllib.parse.urlsplit(str(url)).scheme.lower() if url else ""
    return scheme in EXTERNAL_SCHEMES


def guard_external_links() -> None:
    """pywebview hands every link meant for a new window to webbrowser.open, and on Windows that ends in os.startfile,
    which runs whatever handler claims the scheme. The app's own uses (Open in Browser, Help) pass through this too."""
    real = webbrowser.open
    if getattr(real, "syntropy_guard", False):
        return

    def checked(url: str, *args: Any, **kwargs: Any) -> bool:
        if not may_leave(url):
            log.warning("Refused to open a link with an unknown scheme: %s", _scheme_only(url))
            return False
        return real(url, *args, **kwargs)

    checked.syntropy_guard = True       # type: ignore[attr-defined]
    webbrowser.open = checked


def only_when_clicked(person_acted: Callable[[], bool]) -> Any:
    """What pywebview's platform modules get in place of the webbrowser module: a page can click a link from script,
    with nobody there, so opening it also takes a person's click just now."""

    def page_link(url: str, *args: Any, **kwargs: Any) -> bool:
        if not person_acted():
            log.warning("Refused a link opened by a page without a click: %s", _scheme_only(url))
            return False
        return webbrowser.open(url, *args, **kwargs)

    return types.SimpleNamespace(open=page_link)


def _scheme_only(url: Any) -> str:
    return str(url).split(":", 1)[0][:40]        # addresses can carry tokens: the log keeps the scheme


def drop_bridge_call(*_args: Any, **_kwargs: Any) -> None:
    """In place of pywebview's js_bridge_call, which every page can reach and which moves the window. The app doesn't
    use that bridge: its Content-Security-Policy stops it working, and the app has its own (mac_window.py)."""


# ---------------------------------------------------------------------------
# The Mac's sign-in sheet (mac_sign_in.py)
# ---------------------------------------------------------------------------

def belongs_in_sheet(url: Optional[str], home: set[Origin]) -> bool:
    """Whether the window, going to this address, would be leaving Syntropy Health. With no home known nothing can be
    called another site, and only web addresses can be opened at all."""
    here = origin(url)
    return bool(home) and here is not None and here not in home


def sheet_may(url: Optional[str]) -> str:
    """What a page in the sheet may do with this address: "load" it there, "leave" for the default mail app (which also
    takes a person's click), or "refuse". Pages with no origin of their own load, and the bar says they have no address."""
    scheme = urllib.parse.urlsplit(url or "").scheme.lower()
    if scheme in ("http", "https", "about", "blob", "data"):
        return "load"
    return "leave" if scheme in EXTERNAL_SCHEMES else "refuse"


def sign_in_ended(url: Optional[str], home: set[Origin]) -> Optional[str]:
    """Where a sign-in came back to: the app's page, as the hash to show ("" if the address names none). None while it's
    still going, which is anywhere that isn't one of this server's own pages, whatever its address says after the #, and
    any other page of this server's (the callback, or the page that asks whose records these are)."""
    if origin(url) not in home:
        return None
    parts = urllib.parse.urlsplit(url or "")
    if parts.fragment.startswith("/"):
        return f"#{parts.fragment}"
    return "" if parts.path in ("", "/") else None


def sign_in_page_shows(url: Optional[str]) -> bool:
    """Whether one of this server's own pages, reached during a sign-in, is for the person to read. The callback's only
    job is to pass tokens on and go to the app; the page after it asks whose records these are, so it has to be seen."""
    return urllib.parse.urlsplit(url or "").path != "/callback"


def sheet_bar(url: Optional[str], home: set[Origin]) -> tuple[str, str]:
    """What the sheet's bar says about this address: the name, and "lock" for https, "open" for plain http, "" where a
    lock would mean nothing (this server's own pages, and pages with no address)."""
    here = origin(url)
    if here is None:
        return site_name(url), ""
    if here in home:
        return "Syntropy Health", ""
    return here[1], "lock" if here[0] == "https" else "open"
