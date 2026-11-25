"""
The household server this computer has joined (paired with) instead of running its own, and the token that gets it
through that server's network door.

What isn't secret is in the app's preferences (desktop.json): the server's address and name, the key it showed when this
computer paired (its pin) and which server it is. The token is a secret, kept the way the database key is
(app.core.keystore) but in an item of its own, so neither can disturb the other: in the login Keychain on a Mac (service
"Syntropy Health server pairing"), protected with DPAPI on Windows (kept in desktop.json, so deleting the data folder
deletes it), and elsewhere, or with SYNTROPY_KEY_STORE=file, in a file in the data folder that only this account can read.
"""

from __future__ import annotations

import base64
import hashlib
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
# What desktop.json holds about the joined server. "role" is "join" while it has one.
KEYS = ("role", "server", "server_name", "server_pin", "server_id", "server_token_store", "server_token_dpapi")


class Pairing:
    def __init__(self, prefs: Any, data: Path):
        self.prefs = prefs
        self.data = data

    # ------------------------------------------------------------------ what's known
    @property
    def url(self) -> Optional[str]:
        return self.prefs.get("server") if self.prefs.get("role") == "join" else None

    @property
    def pin(self) -> Optional[str]:
        pin = self.prefs.get("server_pin")
        return pin if isinstance(pin, str) and pin else None

    @property
    def name(self) -> Optional[str]:
        url = self.url
        return self.prefs.get("server_name") or (urlsplit(url).hostname if url else None)

    @property
    def complete(self) -> bool:
        """Paired, with a key to hold the server to. A Mac that joined before servers had a door has neither."""
        return bool(self.url and self.pin)

    @property
    def stale(self) -> bool:
        """Joined the old way (plain http, no key): it can't get through that server's door now."""
        return self.prefs.get("role") == "join" and not self.complete

    # ------------------------------------------------------------------ keeping it
    def save(self, url: str, name: Optional[str], pin: str, server_id: Optional[str], token: str) -> None:
        if not joining.TOKEN.fullmatch(token or ""):
            raise ValueError("That isn't a pairing token.")
        store, extra = self._save_token(token)
        self.prefs.update({"server": url, "server_name": name, "server_pin": pin, "server_id": server_id,
                           "server_token_store": store, "server_token_dpapi": extra, "role": "join"})

    def token(self) -> Optional[str]:
        """None when there isn't one. Raises keystore.Unreachable when the Keychain can't answer now (locked)."""
        store = self.prefs.get("server_token_store")
        if store == keystore.KEYCHAIN:
            done = keystore._keychain_tool(["find-generic-password", "-s", SERVICE, "-a", self._account(), "-w"])
            if done.returncode == keystore._KEYCHAIN_NOT_FOUND:
                return None
            if done.returncode:
                raise keystore.Unreachable(f"The Keychain didn't answer: {done.stderr.strip()[:200]}")
            value = done.stdout.strip()
        elif store == keystore.DPAPI:
            try:
                value = keystore._dpapi(base64.b64decode(self.prefs.get("server_token_dpapi") or ""), protect=False).decode()
            except (OSError, ValueError, AttributeError) as exc:
                log.warning("Windows' protected storage couldn't open the pairing: %s", exc)
                return None
        else:
            try:
                value = self._file().read_text(encoding="utf-8").strip()
            except OSError:
                return None
        return value if joining.TOKEN.fullmatch(value) else None

    def forget(self) -> None:
        """"Use a Different Server…", and uninstalling with the data: the token wherever it was kept, and the rest."""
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

    # ------------------------------------------------------------------ the secret
    def _account(self) -> str:
        """One item per data folder: the app, and a copy of the code with a folder of its own, don't share one."""
        return "folder-" + hashlib.sha256(str(self.data.resolve()).encode()).hexdigest()[:24]

    def _file(self) -> Path:
        return self.data / TOKEN_FILE

    def _save_token(self, token: str) -> tuple[str, Optional[str]]:
        wanted = keystore.wanted_store()
        try:
            if wanted == keystore.KEYCHAIN:
                self._keychain_write(token)
                done = keystore._keychain_tool(["find-generic-password", "-s", SERVICE, "-a", self._account(), "-w"])
                if done.returncode or done.stdout.strip() != token:
                    raise keystore.CantSave("The Keychain didn't give the pairing back as it was saved.")
                self._file().unlink(missing_ok=True)
                return keystore.KEYCHAIN, None
            if wanted == keystore.DPAPI:
                sealed = keystore._dpapi(token.encode(), protect=True, description=DPAPI_DESCRIPTION)
                if keystore._dpapi(sealed, protect=False) != token.encode():
                    raise keystore.CantSave("Windows' protected storage didn't give the pairing back as it was saved.")
                self._file().unlink(missing_ok=True)
                return keystore.DPAPI, base64.b64encode(sealed).decode()
        except (keystore.CantSave, keystore.Unreachable, OSError, ValueError, AttributeError) as exc:
            log.warning("Keeping the server pairing in a file in the data folder: %s", exc)
        self._write_file(token)
        return keystore.FILE, None

    def _keychain_write(self, token: str) -> None:
        """Through the tool's standard input, as keystore does: a command line can be seen by every program."""
        import subprocess
        keychain = " ".join(f'"{k}"' for k in keystore._keychain_args())
        command = (f'add-generic-password -U -s "{SERVICE}" -a "{self._account()}" -l "{SERVICE}" '
                   f'-j "Lets this computer through the household server door. Deleting it means pairing again." '
                   f'-T "{keystore.SECURITY_TOOL}" -w "{token}" {keychain}\n')
        try:
            done = subprocess.run([keystore.SECURITY_TOOL, "-i"], input=command, capture_output=True, text=True,
                                  timeout=keystore._KEYCHAIN_WAIT_S)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise keystore.CantSave(f"The Keychain didn't answer: {exc}") from exc
        if done.returncode:
            raise keystore.CantSave(f"The Keychain didn't take it: {done.stderr.strip()[:200]}")

    def _write_file(self, token: str) -> None:
        path = self._file()
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(token)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
