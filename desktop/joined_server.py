"""
The household server this computer has joined (paired with) instead of running its own, and what gets it through that
server's network door.

Everything the app acts on is kept together as one secret: the token, the server's address, the key it showed when this
computer paired (its pin), its name and its id. The app sends the token only to that address and only to that key, so
none of them may come from a plain file: whoever could change the address or the pin there could have the token sent
elsewhere. The secret is kept the way the database key is (app.core.keystore), in an item of its own so neither can
disturb the other: in the login Keychain on a Mac (service "Syntropy Health server pairing"), protected with DPAPI on
Windows (kept in desktop.json, so deleting the data folder deletes it), and elsewhere, or with SYNTROPY_KEY_STORE=file, in
a file in the data folder that only this account can read. (Anything running as this account can still ask the Keychain
or DPAPI for it, or replace it: that's the same for the database key.)

desktop.json says only that this computer has joined a server, and that server's address and name, for anyone reading the
file: the app doesn't act on those copies.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

from app.core import keystore
from app.services import joining

log = logging.getLogger("syntropy.desktop")

SERVICE = "Syntropy Health server pairing"
TOKEN_FILE = "server-pairing.token"
DPAPI_DESCRIPTION = "Syntropy Health server pairing"
# What desktop.json holds about the joined server. "role" is "join" while it has one; "server" and "server_name" are
# copies for reading only. "server_pin" and "server_id" are only ever removed: earlier versions kept them there.
KEYS = ("role", "server", "server_name", "server_pin", "server_id", "server_token_store", "server_token_dpapi")


class Pairing:
    def __init__(self, prefs: Any, data: Path):
        self.prefs = prefs
        self.data = data
        self._held: Optional[dict[str, Any]] = None
        self._read = False                          # the store has been asked
        self.unreadable: Optional[str] = None       # why it couldn't answer (a locked Keychain), when it couldn't

    # ------------------------------------------------------------------ what's known
    def held(self) -> Optional[dict[str, Any]]:
        """The secret, read once from its store. None when there's none, or the store can't answer (``unreadable``)."""
        if not self._read:
            self.reload()
        return self._held

    def reload(self) -> None:
        self._read, self._held, self.unreadable = True, None, None
        if self.prefs.get("role") != "join":
            return
        try:
            self._held = _valid(self._load())
        except keystore.Unreachable as exc:
            self.unreadable = str(exc)
            log.warning("The server pairing can't be read now: %s", exc)

    @property
    def joining(self) -> bool:
        """This computer has joined a server, whether or not its secret can be read right now."""
        return self.prefs.get("role") == "join" and (self.held() is not None or self.unreadable is not None)

    @property
    def url(self) -> Optional[str]:
        held = self.held()
        if held:
            return held["url"]
        # Only while the store can't answer: the copy in desktop.json, to say which server can't be opened. Nothing is
        # sent there without the secret, and the window trusts no key for it.
        return self.prefs.get("server") if self.joining else None

    @property
    def pin(self) -> Optional[str]:
        held = self.held()
        return held["pin"] if held else None

    @property
    def server_id(self) -> Optional[str]:
        held = self.held()
        return held.get("server_id") if held else None

    @property
    def name(self) -> Optional[str]:
        held = self.held()
        if held and held.get("name"):
            return held["name"]
        url = self.url
        return (None if held else self.prefs.get("server_name")) or (urlsplit(url).hostname if url else None)

    @property
    def complete(self) -> bool:
        return self.held() is not None

    @property
    def stale(self) -> bool:
        """desktop.json says joined, and the store says there's nothing: joined the old way (plain http, no key), or the
        secret was removed. Either way it can't get through that server's door now."""
        return self.prefs.get("role") == "join" and self.held() is None and self.unreadable is None

    def token(self) -> Optional[str]:
        """None when there isn't one. Raises keystore.Unreachable when its store can't answer now (a locked Keychain)."""
        if self.unreadable is not None:
            self.reload()
            if self.unreadable is not None:
                raise keystore.Unreachable(self.unreadable)
        held = self.held()
        return held["token"] if held else None

    # ------------------------------------------------------------------ keeping it
    def save(self, url: str, name: Optional[str], pin: str, server_id: Optional[str], token: str) -> None:
        secret = _valid({"token": token, "url": url, "pin": pin, "name": name, "server_id": server_id})
        if secret is None:
            raise ValueError("That isn't a pairing this app can keep.")
        store, sealed = self._save(_encode(secret))
        self._held, self._read, self.unreadable = secret, True, None
        self.prefs.update({"server": url, "server_name": name, "server_pin": None, "server_id": None,
                           "server_token_store": store, "server_token_dpapi": sealed, "role": "join"})

    def forget(self) -> None:
        """"Use a Different Server…", pairing again, and uninstalling with the data: the secret wherever it was kept, and
        the rest."""
        if self.prefs.get("server_token_store") == keystore.KEYCHAIN or keystore.wanted_store() == keystore.KEYCHAIN:
            for _ in range(20):         # one, normally; never for ever
                try:
                    done = keystore._keychain_tool(["delete-generic-password", "-s", SERVICE, "-a", self._account()])
                except keystore.Unreachable as exc:
                    log.warning("Couldn't remove the pairing from the Keychain: %s", exc)
                    break
                if done.returncode:
                    break
        self._file().unlink(missing_ok=True)
        self.prefs.update({key: None for key in KEYS})
        self._held, self._read, self.unreadable = None, True, None

    # ------------------------------------------------------------------ the store
    def _account(self) -> str:
        """One item per data folder: the app, and a copy of the code with a folder of its own, don't share one."""
        return "folder-" + hashlib.sha256(str(self.data.resolve()).encode()).hexdigest()[:24]

    def _file(self) -> Path:
        return self.data / TOKEN_FILE

    def _load(self) -> Optional[dict[str, Any]]:
        store = self.prefs.get("server_token_store")
        if store == keystore.KEYCHAIN:
            done = keystore._keychain_tool(["find-generic-password", "-s", SERVICE, "-a", self._account(), "-w"])
            if done.returncode == keystore._KEYCHAIN_NOT_FOUND:
                return None
            if done.returncode:
                raise keystore.Unreachable(f"The Keychain didn't answer: {done.stderr.strip()[:200]}")
            return _decode(done.stdout.strip())
        if store == keystore.DPAPI:
            try:
                return _decode(keystore._dpapi(base64.b64decode(self.prefs.get("server_token_dpapi") or ""), protect=False).decode())
            except (OSError, ValueError, AttributeError) as exc:
                log.warning("Windows' protected storage couldn't open the pairing: %s", exc)
                return None
        try:
            return _decode(self._file().read_text(encoding="utf-8").strip())
        except OSError:
            return None

    def _save(self, value: str) -> tuple[str, Optional[str]]:
        wanted = keystore.wanted_store()
        try:
            if wanted == keystore.KEYCHAIN:
                self._keychain_write(value)
                done = keystore._keychain_tool(["find-generic-password", "-s", SERVICE, "-a", self._account(), "-w"])
                if done.returncode or done.stdout.strip() != value:
                    raise keystore.CantSave("The Keychain didn't give the pairing back as it was saved.")
                self._file().unlink(missing_ok=True)
                return keystore.KEYCHAIN, None
            if wanted == keystore.DPAPI:
                sealed = keystore._dpapi(value.encode(), protect=True, description=DPAPI_DESCRIPTION)
                if keystore._dpapi(sealed, protect=False) != value.encode():
                    raise keystore.CantSave("Windows' protected storage didn't give the pairing back as it was saved.")
                self._file().unlink(missing_ok=True)
                return keystore.DPAPI, base64.b64encode(sealed).decode()
        except (keystore.CantSave, keystore.Unreachable, OSError, ValueError, AttributeError) as exc:
            log.warning("Keeping the server pairing in a file in the data folder: %s", exc)
        self._write_file(value)
        return keystore.FILE, None

    def _keychain_write(self, value: str) -> None:
        """Through the tool's standard input, as keystore does: a command line can be seen by every program. Never when a
        keychain file is named and isn't there (keystore.named_keychain_missing): the tool could put it in the login
        keychain instead."""
        import subprocess
        if keystore.named_keychain_missing():
            raise keystore.CantSave("The keychain file named by SYNTROPY_KEYCHAIN_FILE isn't there.")
        keychain = " ".join(f'"{k}"' for k in keystore._keychain_args())
        command = (f'add-generic-password -U -s "{SERVICE}" -a "{self._account()}" -l "{SERVICE}" '
                   f'-j "Lets this computer through the household server door. Deleting it means pairing again." '
                   f'-T "{keystore.SECURITY_TOOL}" -w "{value}" {keychain}\n')
        try:
            done = subprocess.run([keystore.SECURITY_TOOL, "-i"], input=command, capture_output=True, text=True,
                                  timeout=keystore._KEYCHAIN_WAIT_S)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise keystore.CantSave(f"The Keychain didn't answer: {exc}") from exc
        if done.returncode:
            raise keystore.CantSave(f"The Keychain didn't take it: {done.stderr.strip()[:200]}")

    def _write_file(self, value: str) -> None:
        path = self._file()
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(value)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def _encode(secret: dict[str, Any]) -> str:
    # base64url: nothing in it needs quoting on the Keychain tool's command line.
    return base64.urlsafe_b64encode(json.dumps(secret, separators=(",", ":")).encode()).decode()


def _decode(value: str) -> Optional[dict[str, Any]]:
    try:
        decoded = json.loads(base64.urlsafe_b64decode(value.encode()))
    except ValueError:
        return None
    return decoded if isinstance(decoded, dict) else None


def _valid(secret: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """The secret as the app may act on it: a token, a canonical door address, a pin. Anything else is no secret."""
    if not isinstance(secret, dict):
        return None
    token, url, pin = secret.get("token"), secret.get("url"), secret.get("pin")
    if not (isinstance(token, str) and joining.TOKEN.fullmatch(token) and isinstance(url, str)
            and joining.normalize(url) == url and isinstance(pin, str) and pin):
        return None
    name, server_id = secret.get("name"), secret.get("server_id")
    return {"token": token, "url": url, "pin": pin, "name": name if isinstance(name, str) and name else None,
            "server_id": server_id if isinstance(server_id, str) else None}
