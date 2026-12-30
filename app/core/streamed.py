"""An answer sent piece by piece, that ends when whoever asked for it leaves."""

from __future__ import annotations

from typing import Any

import anyio
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse


class Streamed(StreamingResponse):
    """Closes what its pieces come from, however the answer ends. Starlette only lets go of it, and until Python happens to
    clean it up a file stays open, or goes on being made for nobody."""

    def __init__(self, content: Any, *args: Any, **kwargs: Any) -> None:
        super().__init__(content, *args, **kwargs)
        self._close = getattr(content, "close", None)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            if self._close:
                with anyio.CancelScope(shield=True):        # also when it ends because someone left
                    await run_in_threadpool(self._close)
