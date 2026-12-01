"""
Computers and browsers paired with this server ("screens").

Pairing a screen only lets it through the network door (app.services.door): whoever uses it still signs in with their
own password, and sees what their account sees. Phones are different (app.store.devices): they send someone's data, and
their token is their sign-in.

A screen is paired with a code made on this server (Settings → Security → Pair a computer), proven the same way as a
phone's (POST /api/devices/pair/hello), and gets a token. The Mac and Windows apps keep that token and, to open their
window, swap it for a one-time ticket (ticket, redeem) that sets the screen's cookie in the window. A browser, when
browsers are allowed (settings ``network.browsers``), types the code on the door's own page and gets the cookie
straight away.
"""

from __future__ import annotations

import secrets
import threading
import time
from typing import Any, Optional

from app.core import security
from app.core.db import audit, db, new_id, read, rows_to_dicts

TOKEN_PREFIX = "sh_screen_"
# Only ever set through the network door, which is HTTPS: the __Host- prefix has browsers refuse it from anything else
# at that name (another port's plain page, a subdomain) and keep it to this exact host.
COOKIE = "__Host-syntropy_screen"
COOKIE_MAX_AGE = 400 * 24 * 3600        # browsers keep a cookie at most about this long; pairing again renews it
CODE_TTL = 10 * 60
TICKET_TTL = 60
SEEN_EVERY_S = 300
KINDS = ("app", "browser")
BROWSERS_SETTING = "network.browsers"

_tickets: dict[str, tuple[str, float]] = {}       # one-time, in memory: a restart only means asking for another
_tickets_lock = threading.Lock()


def create_code(account_id: Optional[str]) -> dict[str, Any]:
    code = security.device_code()
    now = time.time()
    with db() as conn:
        conn.execute("DELETE FROM screen_codes WHERE expires_at < ?", (now,))
        conn.execute("INSERT INTO screen_codes(code_hash, account_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                     (security.hash_token(code), account_id, now, now + CODE_TTL))
    return {"code": security.format_code(code), "expires_at": now + CODE_TTL, "ttl_seconds": CODE_TTL}


def waiting_code_hashes() -> list[str]:
    """For POST /api/devices/pair/hello, which proves the server for any code waiting here: the setup code too, until
    setup is done."""
    from app.core import auth
    with read() as conn:
        hashes = [r["code_hash"] for r in conn.execute("SELECT code_hash FROM screen_codes WHERE expires_at > ?", (time.time(),))]
    if auth.setup_pending():
        hashes.append(security.hash_token(auth.setup_code()))
    return hashes


def claim(code: str, name: str, kind: str) -> Optional[dict[str, Any]]:
    """Redeems a code. Returns the screen's token exactly once."""
    from app.core import auth
    code_hash = security.hash_token(security.normalize_pairing_code(code or ""))
    now = time.time()
    # Before setup, the server's one-time setup code pairs too: the way in for setting up a server with no screen.
    by_setup_code = auth.setup_pending() and auth.setup_code_matches(code)
    with db() as conn:
        row = conn.execute("SELECT account_id, expires_at FROM screen_codes WHERE code_hash = ?", (code_hash,)).fetchone()
        if by_setup_code:
            row = {"account_id": None}
        elif not row or row["expires_at"] < now:
            return None
        else:
            conn.execute("DELETE FROM screen_codes WHERE code_hash = ?", (code_hash,))
        token = TOKEN_PREFIX + security.random_token(32)
        screen_id = new_id("scr")
        kind = kind if kind in KINDS else "browser"
        label = (name or ("Computer" if kind == "app" else "Browser")).strip()[:80]
        conn.execute("INSERT INTO screens(id, name, kind, token_hash, account_id, created_at, last_seen_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)", (screen_id, label, kind, security.hash_token(token), row["account_id"], now, now))
        audit(conn, f"screen:{screen_id}", "screen.paired", {"name": label, "kind": kind})
    return {"screen_id": screen_id, "screen_token": token, "name": label, "kind": kind}


def authenticate(token: Optional[str], *, cookies: bool = True) -> Optional[dict[str, Any]]:
    """The screen holding this token, if it's still paired. Read without the write lock: anyone at the door can send one.
    ``cookies=False`` takes only the token the screen paired with, not one of its window's cookies: what makes new
    cookies (a ticket) or removes the screen mustn't be something a copied cookie can do."""
    if not token or not token.startswith(TOKEN_PREFIX):
        return None
    token_hash = security.hash_token(token)
    with read() as conn:
        row = conn.execute("SELECT * FROM screens WHERE token_hash = ?", (token_hash,)).fetchone() or (conn.execute(
            "SELECT s.* FROM screen_cookies c JOIN screens s ON s.id = c.screen_id WHERE c.token_hash = ?", (token_hash,)).fetchone()
            if cookies else None)
    if not row:
        return None
    screen = dict(row)
    now = time.time()
    if now - (screen.get("last_seen_at") or 0) > SEEN_EVERY_S:
        with db() as conn:
            conn.execute("UPDATE screens SET last_seen_at = ? WHERE id = ?", (now, screen["id"]))
    return screen


def ticket(screen_id: str) -> str:
    """A one-time pass for a desktop app's window to pick up its screen's cookie (GET /api/screens/enter)."""
    value = secrets.token_urlsafe(32)
    now = time.time()
    with _tickets_lock:
        for key in [k for k, (_, at) in _tickets.items() if now - at > TICKET_TTL]:
            del _tickets[key]
        _tickets[value] = (screen_id, now)
    return value


def redeem(value: str) -> Optional[str]:
    """The screen a ticket was made for, once, within a minute."""
    with _tickets_lock:
        held = _tickets.pop(value or "", None)
    if not held or time.time() - held[1] > TICKET_TTL:
        return None
    return held[0]


def token_for_cookie(screen_id: str) -> Optional[str]:
    """A screen's cookie is a token of its own, made fresh each time it enters: the one it paired with stays with the app."""
    token = TOKEN_PREFIX + security.random_token(32)
    with db() as conn:
        if not conn.execute("SELECT 1 FROM screens WHERE id = ?", (screen_id,)).fetchone():
            return None
        # A window keeps the newest few (one may still be open while another starts); older ones stop working.
        conn.execute("DELETE FROM screen_cookies WHERE screen_id = ? AND token_hash NOT IN (SELECT token_hash FROM screen_cookies "
                     "WHERE screen_id = ? ORDER BY created_at DESC LIMIT 3)", (screen_id, screen_id))
        conn.execute("INSERT INTO screen_cookies(token_hash, screen_id, created_at) VALUES (?, ?, ?)",
                     (security.hash_token(token), screen_id, time.time()))
    return token


def list_screens(account_id: Optional[str] = None) -> list[dict[str, Any]]:
    only = " WHERE account_id = ?" if account_id else ""
    with read() as conn:
        return rows_to_dicts(conn.execute(f"SELECT id, name, kind, account_id, created_at, last_seen_at FROM screens{only} "
                                          "ORDER BY created_at DESC", (account_id,) if account_id else ()).fetchall())


def get(screen_id: str) -> Optional[dict[str, Any]]:
    with read() as conn:
        row = conn.execute("SELECT id, name, kind, account_id, created_at, last_seen_at FROM screens WHERE id = ?",
                           (screen_id,)).fetchone()
    return dict(row) if row else None


def revoke(screen_id: str) -> bool:
    with db() as conn:
        row = conn.execute("SELECT name FROM screens WHERE id = ?", (screen_id,)).fetchone()
        if not row:
            return False
        conn.execute("DELETE FROM screen_cookies WHERE screen_id = ?", (screen_id,))
        conn.execute("DELETE FROM screens WHERE id = ?", (screen_id,))
        audit(conn, "user", "screen.revoked", {"id": screen_id, "name": row["name"]})
    return True
