"""How much memory there is for a large piece of work, asked before it's begun."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

PROC, CGROUP = Path("/proc"), Path("/sys/fs/cgroup")


def free() -> Optional[int]:
    """The bytes a large piece of work may take now, or None when it can't be told. Linux stops a program that takes more
    than there is, so there it's what's free now, within what a container is allowed. A Mac or a Windows PC makes room by
    itself, by moving what other programs hold to the disk, so there it's half of all the memory it has."""
    if sys.platform == "linux":
        found = [n for n in (_available(), _left_in_container()) if n is not None]
        return min(found) if found else None
    try:
        return (_windows_total() if os.name == "nt" else os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")) // 2
    except (OSError, ValueError, AttributeError):
        return None


def _available() -> Optional[int]:
    try:
        for line in (PROC / "meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def _left_in_container() -> Optional[int]:
    """What's left of a container's own limit (Docker's --memory), under either kind of control group. The files it has read
    count as used until something else needs the room, so the ones not in use are taken off."""
    for limit, used, idle in (("memory.max", "memory.current", "inactive_file"),
                              ("memory/memory.limit_in_bytes", "memory/memory.usage_in_bytes", "total_inactive_file")):
        try:
            most = int((CGROUP / limit).read_text())            # "max" when there's no limit
            stats = dict(line.split() for line in (CGROUP / limit).with_name("memory.stat").read_text().splitlines())
            return max(0, most - int((CGROUP / used).read_text()) + int(stats.get(idle, 0)))
        except (OSError, ValueError):
            continue
    return None


def _windows_total() -> int:
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                    *((name, ctypes.c_ulonglong) for name in ("total", "free", "page_total", "page_free", "virtual_total", "virtual_free", "extended"))]
    status = Status(length=ctypes.sizeof(Status))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):       # type: ignore[attr-defined]
        raise OSError("GlobalMemoryStatusEx")
    return int(status.total)
