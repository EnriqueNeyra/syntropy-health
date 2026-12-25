"""Whether Windows Firewall keeps other devices from this program.

Windows asks once, when a program first listens on the network. Cancel, or closing the question, leaves a rule that blocks
the program from then on: the network door is open, as far as this server can tell, and nothing ever arrives. The rules
can be read without an administrator, from the registry; changing one takes one, so the app says where.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from typing import Optional

from app.core import windows

log = logging.getLogger("syntropy.network")

RULES = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules"
PROFILES = {1: "domain", 2: "private", 4: "public"}      # NET_FW_PROFILE_TYPE2
CHECK_EVERY = 60.0

_state = {"blocked": False, "at": -CHECK_EVERY}
_lock = threading.Lock()


def blocks_this_program() -> bool:
    """The last answer, looked up again beside the caller when it's a minute old."""
    if sys.platform != "win32":
        return False
    if time.monotonic() - _state["at"] >= CHECK_EVERY and _lock.acquire(blocking=False):
        threading.Thread(target=_look, daemon=True, name="firewall").start()
    return bool(_state["blocked"])


def _look() -> None:
    try:
        profiles = blocked_profiles(_rules(), [sys.executable, getattr(sys, "_base_executable", sys.executable)])
        _state["blocked"] = bool(profiles) and bool(profiles & (_current_profiles() or profiles))
    except Exception:  # noqa: BLE001 - only a hint: the door works or doesn't regardless
        log.exception("Couldn't read Windows Firewall's rules")
    finally:
        _state["at"] = time.monotonic()
        _lock.release()


def blocked_profiles(rules: list[str], programs: list[str]) -> set[str]:
    """The kinds of network on which a rule turns away connections to one of ``programs``. A rule reads
    v2.32|Action=Block|Active=TRUE|Dir=In|Protocol=6|Profile=Public|App=C:\\...\\x.exe|Name=x|. No Profile means every kind,
    and no Protocol every protocol."""
    mine = {_same_case(p) for p in programs if p}
    found: set[str] = set()
    for rule in rules:
        parts = [part.partition("=") for part in rule.split("|")]
        fields = {key.lower(): value for key, _, value in parts}
        if (fields.get("action", "").lower(), fields.get("active", "").lower(), fields.get("dir", "").lower()) != ("block", "true", "in"):
            continue
        if fields.get("protocol", "6") != "6" or "lport" in fields or _same_case(fields.get("app", "")) not in mine:
            continue
        found |= {value.lower() for key, _, value in parts if key.lower() == "profile"} or set(PROFILES.values())
    return found


def _same_case(path: str) -> str:
    return os.path.expandvars(path).replace("/", "\\").lower()


def _rules() -> list[str]:
    import winreg

    found = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RULES) as key:
        for index in range(winreg.QueryInfoKey(key)[1]):
            value = winreg.EnumValue(key, index)[1]
            if isinstance(value, str):
                found.append(value)
    return found


def _current_profiles() -> Optional[set[str]]:
    """The kinds of network this computer is on now, or None if Windows won't say."""
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "(New-Object -ComObject HNetCfg.FwPolicy2).CurrentProfileTypes"],
                             capture_output=True, text=True, timeout=20, check=False, env=windows.powershell_env(),
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
        return {name for bit, name in PROFILES.items() if int(out) & bit}
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
