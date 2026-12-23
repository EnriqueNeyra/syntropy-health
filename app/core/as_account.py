"""Root's share of the work on a Linux server is small: installing a version, and reading or writing the folder an
administrator names. What's in the data folder belongs to the service's account, which decides what every name in it is and
can change that at any moment. So root doesn't work in there: that account does, in a process of its own.

By fork rather than by starting the command again: while an update is being undone, the program on the disk is already
another version, which may not know what it's being asked."""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path
from typing import Callable, Optional


def owner_of(*paths: Path) -> Optional[int]:
    """The account that the first of these not owned by root belongs to, when this is root. Otherwise None: do it here."""
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        return None
    for path in paths:
        try:
            uid = os.lstat(path).st_uid
        except FileNotFoundError:
            continue
        if uid:
            return uid
    return None


def _become(uid: int) -> None:
    import pwd
    try:
        account = pwd.getpwuid(uid)
    except KeyError:            # an account from another computer, or one that's gone
        os.setgroups([])
        os.setgid(uid)
    else:
        os.initgroups(account.pw_name, account.pw_gid)
        os.setgid(account.pw_gid)
    os.setuid(uid)              # last, and for good: nothing after this can be root again


def run(uid: Optional[int], work: Callable[[], Optional[str]]) -> Optional[str]:
    """What ``work`` returns, done as the account ``uid``. None: here and as whoever this is. An OSError in there is raised here."""
    if uid is None:
        return work()
    sys.stdout.flush()
    sys.stderr.flush()
    answer, tell = os.pipe()
    child = os.fork()
    if not child:
        try:
            os.close(answer)
            try:
                _become(uid)
                said: dict = {"result": work()}
            except OSError as exc:
                said = {"errno": exc.errno, "text": exc.strerror or str(exc), "file": str(exc.filename) if exc.filename else None}
            with os.fdopen(tell, "w", encoding="utf-8") as out:
                json.dump(said, out)
            sys.stdout.flush()
            sys.stderr.flush()
        except BaseException:
            traceback.print_exc()
        finally:
            os._exit(0)         # never on to what the parent was doing
    os.close(tell)
    with os.fdopen(answer, encoding="utf-8") as source:
        raw = source.read()
    os.waitpid(child, 0)
    try:
        said = json.loads(raw)
    except ValueError:
        raise OSError("it stopped before it was done") from None
    if "result" in said:
        return said["result"]
    raise OSError(said["errno"], said["text"], said["file"]) if said["errno"] else OSError(said["text"])
