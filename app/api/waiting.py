"""Work asked for in one request that can take minutes: a backup of years of records, on a small computer."""

from __future__ import annotations

import contextvars
import json
import logging
import threading
from concurrent.futures import Future
from typing import Any, Callable, Iterator

from fastapi import HTTPException, Request
from fastapi.encoders import jsonable_encoder

from app.api import failures
from app.core.streamed import Streamed
from app.services import network

log = logging.getLogger("syntropy.api")

SOON = 15.0             # what's done or refused by then is answered like anything else
SIGN_OF_LIFE = 10.0     # and after that a space goes out this often: Safari gives up on a connection that's silent for a minute


def in_background(work: Callable[[], Any], name: str) -> Future:
    """Runs ``work`` in a thread of its own, as whoever asked for it."""
    done: Future = Future()

    def run() -> None:
        try:
            done.set_result(work())
        except BaseException as exc:  # noqa: BLE001 - for whoever is waiting for it
            done.set_exception(exc)
    threading.Thread(target=contextvars.copy_context().run, args=(run,), name=name, daemon=True).start()
    return done


def finished(done: Future, within: float) -> bool:
    try:
        done.exception(within)
    except TimeoutError:
        return False
    return True


def when_done(request: Request, work: Callable[[], dict[str, Any]], name: str) -> Any:
    """The answer to a request. One that comes late is JSON all the same, with spaces before it. By then it's too late to change
    the status, so a failure is said inside: {"detail", "failed": its status} (api.js throws it like any other)."""
    here = network.from_this_computer(request)
    done = in_background(work, name)
    if finished(done, SOON):
        return done.result()

    def answer() -> Iterator[bytes]:
        yield b" "
        while not finished(done, SIGN_OF_LIFE):
            yield b" "
        try:
            said = done.result()
        except Exception as exc:  # noqa: BLE001
            status, answer = failures.said(exc, here)
            if not isinstance(exc, HTTPException):
                log.exception("%s failed", name)
            said = {**answer, "failed": status}
        yield json.dumps(jsonable_encoder(said)).encode()

    return Streamed(answer(), media_type="application/json", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
