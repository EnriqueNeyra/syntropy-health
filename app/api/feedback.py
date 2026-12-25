"""Send feedback (Settings → About): what someone writes goes to Syntropy Labs through its relay
(cloudflare-worker/feedback.js), when they press Send and never before. Opening the dialog asks the relay whether it's taking
any, and says nothing about anyone. Nothing here asks it anything until then.

Goes: their words, an address for a reply if they typed one, and the version, how it's installed, the system and the
browser, all of it shown in the dialog. Nothing else does: not who they are, whose record is open, this server's address
or its log. Anyone who's signed in can send it, since it's about the app and not about anyone's record.

Never from the iPhone app, whose page in the App Store says that it collects nothing: Apple counts a form in a page the app
shows. There the page offers an email instead, and this neither asks the relay anything nor sends it what comes.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app.core import auth, config, context
from app.core.tries import Tries
from app.services import problem_report

log = logging.getLogger("syntropy.feedback")
router = APIRouter(prefix="/api/feedback", tags=["feedback"], dependencies=[Depends(auth.require_user)])

MOST_CHARACTERS = 4000
ASK_SECONDS = 3
_tries = Tries(limit=20, window=3600)       # each account's, so that nobody uses this server to flood the relay


def _relay() -> str:
    """SYNTROPY_FEEDBACK_URL is for trying it against a relay on this computer, and for a fork that runs its own."""
    return config.env("SYNTROPY_FEEDBACK_URL") or config.DEFAULT_FEEDBACK_URL


def _key() -> dict[str, str]:
    key = config.relay_key()
    return {config.RELAY_KEY_HEADER: key} if key else {}


def _can_send() -> bool:
    """The relay takes only what a release build sends, so a copy built from the source code offers GitHub instead."""
    return config.official_build() or bool(config.env("SYNTROPY_FEEDBACK_URL"))


def _in_iphone_app(request: Request) -> bool:
    """Every version of the phone apps adds this name to its pages' requests. An Android phone's also say Android."""
    agent = request.headers.get("user-agent", "")
    return "SyntropyHealthApp/" in agent and "Android" not in agent


async def _open() -> bool:
    """Whether what's written would be taken. If it wouldn't, or nobody can say within a few seconds, the page opens the report
    on GitHub: a form that only ever refuses is worse than none. A relay from before there was feedback answers 404.

    The time is for all of it. httpx's own limit starts again for each step, and doesn't count looking up the name."""
    if not _can_send():
        return False
    try:
        async with asyncio.timeout(ASK_SECONDS), httpx.AsyncClient(timeout=ASK_SECONDS) as client:
            said = await client.get(_relay(), headers=_key())
        answer = said.json() if said.status_code == 200 else None
    except (httpx.HTTPError, ValueError, TimeoutError) as exc:
        log.info("Couldn't ask whether feedback is open: %s", type(exc).__name__)
        return False
    return isinstance(answer, dict) and answer.get("open") is True


@router.get("")
async def opened(request: Request) -> dict[str, Any]:
    """For the dialog, each time someone opens it."""
    return await run_in_threadpool(_about, not _in_iphone_app(request) and await _open())


def _about(available: bool) -> dict[str, Any]:
    principal = context.principal()
    owner = principal is None or principal.owner
    return {"available": available, "version": config.APP_VERSION, "install": problem_report.install(), "system": problem_report.system(),
            # Not sent. For the GitHub form, and only to the owner: it usually names their account on this computer.
            **({"log": problem_report.log_location()} if owner else {})}


_SYSTEMS = "iPad|iPhone|Android|Mac|Windows|ChromeOS|Linux"
_BROWSER = re.compile(rf"The (?:Mac|Windows) app|The (?:iPhone|Android) app [\d.]{{1,12}}|(?:Edge|Firefox|Opera|Chrome|Safari)(?: on (?:{_SYSTEMS}))?|{_SYSTEMS}")


class Feedback(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")      # the page's own, the same when it sends the same thing again
    words: str = Field(max_length=MOST_CHARACTERS)
    email: str = Field("", max_length=254)
    browser: str = ""

    @field_validator("browser", mode="before")
    @classmethod
    def _a_name_we_give_it(cls, value: Any) -> str:
        """One of the names in feedback.js, or nothing: a browser's own text can say more than this should."""
        return value if isinstance(value, str) and _BROWSER.fullmatch(value) else ""

    @field_validator("words", "email", mode="before")
    @classmethod
    def _whole_characters(cls, value: Any) -> Any:
        """Half an emoji, which a page can cut one down to, would otherwise have the whole message refused."""
        return value.encode("utf-8", "replace").decode().strip() if isinstance(value, str) else value

    @field_validator("words")
    @classmethod
    def _something(cls, value: str) -> str:
        if not value:
            raise ValueError("Write something first.")
        return value

    @field_validator("email")
    @classmethod
    def _address(cls, value: str) -> str:
        if value and not re.fullmatch(r"[^\s@<>\"',;:]+@[^\s@<>\"',;:]+\.[^\s@<>\"',;:.]+", value):
            raise ValueError("That doesn't look like an email address.")
        return value


# What the relay says when it doesn't take something.
_REFUSED = {
    "closed": "Syntropy Labs isn't taking feedback from the app right now.",
    "too_fast": "That's a lot at once. Try again in a minute.",
    "too_many": "That's as much as can be sent from one place in a day. Try again in a day.",
    "full": "More feedback came in than can be read. Try again in a day.",
    "release_build_required": "This version can't send feedback. Update Syntropy Health, or report it on GitHub.",
    "invalid": "This version can't send feedback. Update Syntropy Health, or report it on GitHub.",
}


def _not_sent(why: str, status: int = 503, *, maybe: bool = False) -> JSONResponse:
    return JSONResponse({"detail": why, "maybe": maybe}, status_code=status)


@router.post("")
def send(feedback: Feedback, request: Request) -> Any:
    """Says it was sent only when the relay says it has it. `maybe` is when nobody can tell: sending the same id again is
    safe, since the relay keeps one of each."""
    principal = context.principal()
    if _in_iphone_app(request) or feedback.browser.startswith("The iPhone app"):      # a page that's been open since before
        return _not_sent("The iPhone app doesn't send feedback itself. Email contact@syntropylabs.io, or report it on GitHub.", 403)
    if not _can_send():
        return _not_sent("This copy was built from the source code, so it reports on GitHub.")
    if not _tries.admit(str(principal and principal.account_id)):
        return _not_sent("That's a lot from one person. Try again in an hour.", 429)
    try:
        with httpx.Client(timeout=15.0) as client:
            said = client.post(_relay(), headers=_key(), json={
                "id": feedback.id, "words": feedback.words, "email": feedback.email, "version": config.APP_VERSION,
                "install": problem_report.install(), "system": problem_report.system(), "browser": feedback.browser})
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        log.warning("Feedback wasn't sent: %s", type(exc).__name__)
        return _not_sent("Syntropy Labs couldn't be reached. Check that the computer Syntropy Health runs on is online.")
    except httpx.HTTPError as exc:
        log.warning("Feedback may not have been sent: %s", type(exc).__name__)
        return _not_sent("The connection dropped before Syntropy Labs answered.", maybe=True)
    try:
        answer = said.json()
    except ValueError:
        answer = None
    if said.status_code == 200 and isinstance(answer, dict) and answer.get("ok") is True:
        return {"sent": True}
    why = str(answer.get("error")) if isinstance(answer, dict) else "closed" if said.status_code == 404 else ""      # a relay from before there was any
    log.warning("Feedback wasn't sent: the relay answered %s %s", said.status_code, why if why in _REFUSED else "")
    if why in _REFUSED:
        return _not_sent(_REFUSED[why], 429 if said.status_code == 429 else 503)
    return _not_sent("Something went wrong at Syntropy Labs' end.", maybe=said.status_code >= 500 or said.status_code == 200)
