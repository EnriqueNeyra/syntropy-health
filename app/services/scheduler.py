"""
Background scheduler.

Runs inside the server process: every few minutes it syncs connections that are due
(EHRs daily, wearables every few hours by default) and prunes expired sessions and
OAuth state. Disable with ``SYNTROPY_SCHEDULER=false``.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

from app.core import settings
from app.core.db import db
from app.services import backup_schedule, restored_access, sync
from app.store import biometrics

log = logging.getLogger("syntropy.scheduler")

TICK_SECONDS = 300
AT_ONCE = 3     # a slow health system shouldn't hold up the wearables behind it, and a laptop shouldn't run them all at once
_task: Optional[asyncio.Task] = None
last_tick_at: Optional[float] = None    # for the owner's /api/health


def _due() -> list[dict]:
    return sync.due_connections(float(settings.get("sync.ehr_interval_hours")),
                                float(settings.get("sync.wearable_interval_hours")))


def prune() -> None:
    now = time.time()
    with db() as c:
        c.execute("DELETE FROM user_sessions WHERE expires_at < ?", (now,))
        c.execute("DELETE FROM oauth_pending WHERE expires_at < ?", (now,))
        c.execute("DELETE FROM pairing_codes WHERE expires_at < ?", (now,))
        restored_access.remember_removed(c, now - 365 * 86400)
        c.execute("DELETE FROM audit_log WHERE at < ?", (now - 365 * 86400,))


async def run_once() -> list[str]:
    synced = []
    room = asyncio.Semaphore(AT_ONCE)

    async def one(conn: dict) -> None:
        async with room:
            try:
                await sync.sync_connection(conn["id"], "scheduled")
                synced.append(conn["id"])
            except Exception:  # noqa: BLE001
                log.exception("Scheduled sync failed for %s", conn["id"])
    await asyncio.gather(*(one(conn) for conn in await asyncio.to_thread(_due)))
    await asyncio.to_thread(prune)
    await asyncio.to_thread(backup_schedule.start_if_due)
    from app import main
    await asyncio.to_thread(main.finish_deletes_held_back)
    await asyncio.to_thread(biometrics.resume_stopped_rebuilds)
    global last_tick_at
    last_tick_at = time.time()
    return synced


async def _loop() -> None:
    await asyncio.sleep(20)  # let the server finish starting
    while True:
        try:
            await run_once()
        except Exception:  # noqa: BLE001
            log.exception("Scheduler tick failed")
        await asyncio.sleep(TICK_SECONDS)


def start() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.get_running_loop().create_task(_loop())


async def stop() -> None:
    global _task
    if _task:
        _task.cancel()
        try:
            await _task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        _task = None
