"""Whether anything on this computer is listening on a port, before asking it."""
from __future__ import annotations

import socket


def nobody_on(port: int) -> bool:
    """True when it's certain and known at once. Only Windows needs it: a port nobody listens on says so at once elsewhere, and there
    only once the time to wait for it has run out, which every start did several times. Holding every address of the port for a moment,
    which works only when nobody else has one, takes no time."""
    exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)       # Windows' own
    if exclusive is None:
        return False
    try:
        for family, address, only in ((socket.AF_INET, "0.0.0.0", None), (socket.AF_INET6, "::", 1), (socket.AF_INET6, "::", 0)):
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.setsockopt(socket.SOL_SOCKET, exclusive, 1)
                if only is not None:
                    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, only)
                s.bind((address, port))
    except (OSError, OverflowError):
        return False
    return True
