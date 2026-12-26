"""Whether this is the only server on its data folder. Starting clears away what a server that was cut off left half done,
and a second one started on the same folder would take what the first is doing for that."""

from __future__ import annotations

import errno
import os
from pathlib import Path
from typing import Optional

from app.core import config

# Windows lets nobody else read what's locked. So it's a byte the file doesn't have: a program that copies or looks through
# the whole folder can still read the file.
PAST_THE_END = 0x7FFF0000

_held: Optional[tuple[Path, int]] = None


def only_server() -> bool:
    """Takes the folder's lock the first time it's asked and keeps it while this program runs: the system lets go of it
    however that ends. False when another server has it. Where a disk can't lock files, this one counts as the only one."""
    global _held
    path = config.data_dir() / "server.lock"
    if _held and _held[0] == path:
        return True
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return True
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, PAST_THE_END, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        return exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK)
    if _held:
        os.close(_held[1])
    _held = (path, fd)
    return True
