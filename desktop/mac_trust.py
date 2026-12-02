"""
The Mac web views' answer to "do you trust this server?" (WKNavigationDelegate's authentication challenge), for both the
window (mac_window._PageDelegate) and the sign-in sheet (mac_sign_in._SheetPage).

WebKit asks for every TLS connection. The household server this computer joined holds a key nothing vouches for, so for
its address (sites.PinnedServer) the answer is the pin: the connection goes ahead only when the leaf certificate's key is
the one this computer paired with, and is cancelled otherwise, before a request is sent on it. Every other site, and
every other kind of challenge, gets the system's own handling, which refuses a certificate nothing vouches for.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional

import Foundation
import Security  # noqa: F401 - loaded first, so a SecTrustRef arrives as an object rather than an opaque pointer
import sites

log = logging.getLogger("syntropy.desktop")

SERVER_TRUST = "NSURLAuthenticationMethodServerTrust"


def leaf_der(trust: Any) -> Optional[bytes]:
    """The DER of the certificate the server presented (the first in its chain)."""
    try:
        chain = Security.SecTrustCopyCertificateChain(trust)
        leaf = chain[0] if chain else None
    except AttributeError:      # before macOS 12's API
        leaf = Security.SecTrustGetCertificateAtIndex(trust, 0)
    return bytes(Security.SecCertificateCopyData(leaf)) if leaf is not None else None


def answer(challenge: Any, handler: Callable[[int, Any], None],
           which: Optional[Callable[[], Optional[sites.PinnedServer]]]) -> None:
    """``which`` says which server is pinned now (None: none). Always calls ``handler`` exactly once, whatever goes
    wrong: WebKit waits for it."""
    decided, joined_server = False, True        # until shown otherwise, a failure here cancels rather than trusts
    try:
        pinned = which() if which else None
        space = challenge.protectionSpace()
        joined_server = (pinned is not None and str(space.authenticationMethod()) == SERVER_TRUST
                         and pinned.covers(space.protocol(), space.host(), space.port()))
        if not joined_server:
            decided = True
            handler(Foundation.NSURLSessionAuthChallengePerformDefaultHandling, None)
            return
        trust = space.serverTrust()
        if trust is not None and pinned.matches_der(leaf_der(trust)):
            decided = True
            handler(Foundation.NSURLSessionAuthChallengeUseCredential, Foundation.NSURLCredential.credentialForTrust_(trust))
            return
        decided = True
        handler(Foundation.NSURLSessionAuthChallengeCancelAuthenticationChallenge, None)
        pinned.refused()
    except Exception:  # noqa: BLE001
        log.exception("Couldn't answer a server's certificate")
        if not decided:
            handler(Foundation.NSURLSessionAuthChallengeCancelAuthenticationChallenge if joined_server
                    else Foundation.NSURLSessionAuthChallengePerformDefaultHandling, None)
