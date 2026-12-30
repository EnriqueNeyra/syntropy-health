"""
An answer that fails partway has to look broken off to whoever is downloading it.

Starlette's ``@app.middleware("http")`` sends the closing piece of an answer before it passes on what went wrong with it. The
server then ends the answer properly, and a browser keeps half a zip file as a finished download. So the innermost layer
notes the failure, and the outermost doesn't let that closing piece through: the connection breaks, as it does without them.
"""

from __future__ import annotations

from typing import Any

_BROKE = "syntropy.broke_off"


class NoteFailures:
    """Added first, so it's the innermost."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        try:
            await self.app(scope, receive, send)
        except BaseException:
            scope[_BROKE] = True
            raise


class BreakOff:
    """Added last, so it's the outermost."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        async def passing(message: Any) -> None:
            if not (scope.get(_BROKE) and message["type"] == "http.response.body" and not message.get("more_body")):
                await send(message)
        await self.app(scope, receive, passing)
