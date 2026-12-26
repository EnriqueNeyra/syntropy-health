"""What goes with feedback (Settings → About → Send feedback), or is filled in on a public GitHub issue instead: the version,
how it's installed and the system. Where the log is stays on the page, for whoever runs the server, and is never sent."""

from __future__ import annotations

import logging
import os
import platform
import sys
from logging.handlers import RotatingFileHandler
from typing import Any, Optional

from app.services import updates

_INSTALLS = {"docker": "Docker", "source": "From a clone (scripts/run.sh)", "linux": "Linux installer", "package": "uv or pipx"}


def install() -> str:
    kind = updates.method()["kind"]
    if kind == "app":
        return "Windows app" if sys.platform == "win32" else "Mac app"
    return _INSTALLS[kind]


def system() -> str:
    """The system's name and version. Not platform.platform(): someone's own Linux kernel can be called anything."""
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]}".strip()
    if sys.platform == "win32":
        return f"Windows {platform.release()}".strip()
    return "Linux" if sys.platform.startswith("linux") else ""


def _log_file() -> Optional[str]:
    """The file this server writes its log to, when it keeps one: the apps' desktop.log, or a service's server.log."""
    for handler in logging.getLogger().handlers:
        if isinstance(handler, RotatingFileHandler):
            return handler.baseFilename
    name = getattr(sys.stdout, "log_file", None)        # app.cli's log, in place of a console
    return str(name) if name else None


def _prints_to_journal() -> bool:
    """Whether what this process prints goes to systemd's journal. JOURNAL_STREAM being set doesn't say so: whatever a service
    starts inherits it, a terminal window included. It names the journal's stream, to compare with our own."""
    stream = os.environ.get("JOURNAL_STREAM")
    for fd in (1, 2):
        try:
            ours = os.fstat(fd)
        except OSError:         # closed
            continue
        if stream == f"{ours.st_dev}:{ours.st_ino}":
            return True
    return False


def log_location() -> dict[str, Any]:
    """A file to open, or a command that prints it, or neither: it's in the window the server was started from."""
    if path := _log_file():
        return {"file": path}
    kind = updates.method()["kind"]
    if kind == "docker":
        return {"command": "docker logs syntropy-health"}
    if kind == "linux":
        return {"command": "journalctl -u syntropy-health"}
    if sys.platform.startswith("linux") and _prints_to_journal():
        return {"command": "journalctl --user -u syntropy-health"}
    return {}
