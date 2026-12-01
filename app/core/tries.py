"""Guessing limits for codes and tokens tried from the network: so many wrong tries from one address in a while, and
then it's told to wait.

Counted before the answer is known and under a lock, so a burst sent at once gets no more tries than the same sent one
by one. There is no limit across all addresses: the codes are long enough (60 bits and up) that guessing from many
addresses gets nowhere, and a limit everyone shares would let one device keep everyone else from pairing.
"""

from __future__ import annotations

import threading
import time

_all: list["Tries"] = []


class Tries:
    def __init__(self, limit: int = 10, window: float = 900) -> None:
        self.limit, self.window = limit, window
        self._seen: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        _all.append(self)

    def admit(self, who: str) -> bool:
        """Counts a try from ``who`` and says whether it may go ahead. Call forgive() if it turns out right."""
        now = time.time()
        with self._lock:
            recent = [t for t in self._seen.get(who, ()) if now - t < self.window]
            if len(recent) >= self.limit:
                self._seen[who] = recent
                return False
            if len(self._seen) > 10000:      # addresses that haven't been back are all that's dropped
                self._seen = {k: v for k, v in self._seen.items() if v and now - v[-1] < self.window}
            self._seen[who] = recent + [now]
            return True

    def forgive(self, who: str) -> None:
        """A right answer: this address's tries are forgotten."""
        with self._lock:
            self._seen.pop(who, None)

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()


def reset_all() -> None:
    """For tests: each starts with nobody having tried anything."""
    for tries in _all:
        tries.clear()
